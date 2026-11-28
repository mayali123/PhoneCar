// SPDX-License-Identifier: GPL-3.0-or-later
/*
 * Qualcomm Sensor Registry (SNS_REG) Server
 * 
 * Copyright (C) 2023 Yassine Oudjana
 */

#include <errno.h>
#include <fcntl.h>
#include <libqrtr.h>
#include <linux/qrtr.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

#include "map.h"
#include "qmi/sns_reg.h"

#define LINE_SIZE	0x100
#define BUFFER_LEN	0x1000

struct qmi_header {
	unsigned char type;
	unsigned short txn_id;
	unsigned short msg_id;
	unsigned short msg_len;
} __attribute__((packed));

static unsigned long registry[KEY_MAX] = { };
static int binary_registry = -1;
/* Runtime writeback only: never modifies factory persist or input files. */
static unsigned char *runtime_data[65536];
static unsigned short runtime_size[65536];

static int handle_group_write(int sock, struct qrtr_packet *packet)
{
 unsigned char *p = packet->data;
 struct qmi_header *h = (void *)p;
 unsigned short id = 0, size = 0, count;
 const unsigned char *value = NULL;
 bool have_id = false, have_data = false, malformed = false;
 size_t offset = sizeof(*h);
 unsigned char response[12];
 unsigned short result = 0x0101;
 while (offset + 3 <= packet->data_len) {
  unsigned char tag = p[offset];
  memcpy(&count, p + offset + 1, 2); offset += 3;
  if (offset + count > packet->data_len) break;
  if (tag == 1) {
   if (have_id || count != 2) { malformed = true; break; }
   memcpy(&id, p + offset, 2); have_id = true;
  }
  if (tag == 2) {
   if (have_data || count < 2) { malformed = true; break; }
   have_data = true; value = NULL;
   memcpy(&size, p + offset, 2);
   if (size <= SNS_REG_GROUP_DATA_MAX_LEN && count == size + 2) value = p + offset + 2;
  }
  offset += count;
 }
 if (!malformed && have_id && have_data && value && size <= SNS_REG_GROUP_DATA_MAX_LEN && offset == packet->data_len) {
  unsigned char *copy = malloc(size ? size : 1);
  if (copy) {
   memcpy(copy, value, size); free(runtime_data[id]); runtime_data[id] = copy;
   runtime_size[id] = size; result = 0;
  }
 }
 memcpy(response, h, sizeof(*h)); response[0] = QMI_RESPONSE;
 response[5] = 5; response[6] = 0;
 response[7] = 2; response[8] = 2; response[9] = 0;
 memcpy(response + 10, &result, 2);
 printf("Runtime-only group write id=%u bytes=%u result=%u\n", id, size, result);
 return qrtr_sendto(sock, packet->node, packet->port, response, sizeof(response));
}

unsigned long *parse_registry(int fd)
{
	FILE *file = fdopen(fd, "r");
	char line[LINE_SIZE];
	unsigned short key;
	unsigned long value;

	if (!file) {
		fprintf(stderr, "Failed to open registry file: %s\n", strerror(errno));
		return NULL;
	}

	while (fgets(line, LINE_SIZE, file)) {
		if (sscanf(line, "%hu %lu", &key, &value) != 2)
			continue;

		if (key >= KEY_MAX) { fclose(file); return NULL; }
		registry[key] = value;
	}

	return registry;
}

int handle_group_request(int sock, struct qrtr_packet *packet, unsigned long *registry)
{
	unsigned int txn_id;
	struct sns_reg_group_req request;
	struct sns_reg_group_resp response = { };
	const struct group *group = NULL;
	size_t index = 0;
	size_t size = 0;
	struct key key;
	struct qrtr_packet out_packet;
	int ret;

	ret = qmi_decode_message(
				&request,
				&txn_id,
				packet,
				QMI_REQUEST,
				SNS_REG_GROUP_MSG_ID,
				sns_reg_group_req_ei
			);
	if (ret < 0) {
		fprintf(stderr, "Failed to decode request\n");
		return ret;
	}

	group = group_by_id(request.id);

	printf("Requested group %04d%s\n", request.id, !group && !group_map_entry_by_id(request.id) ? " unmapped!" : "");

	response.id = request.id;

	if (runtime_data[request.id]) {
        response.data_len = runtime_size[request.id];
        memcpy(response.data, runtime_data[request.id], response.data_len);
    } else if (binary_registry >= 0) {
        const struct map_entry *entry = group_map_entry_by_id(request.id);
        if (!entry || entry->size > sizeof(response.data)) {
            response.result = 0x0101 /* SNS result=failure, sns_err=failed (both u8) */;
        } else {
            ssize_t got = pread(binary_registry, response.data, entry->size, entry->addr);
            response.result = got == (ssize_t)entry->size ? QMI_RESULT_SUCCESS_V01 : 0x0101 /* SNS result=failure, sns_err=failed (both u8) */;
            response.data_len = response.result ? 0 : entry->size;
        }
    } else if (!group) {
		response.result = 0x0101 /* SNS result=failure, sns_err=failed (both u8) */;
	} else {
		response.result = QMI_RESULT_SUCCESS_V01;

		index = 0;

		while ((key = group->keys[index++]).len) {
			if (size + key.len > sizeof(response.data) || (key.id >= 0 && key.len > sizeof(unsigned long))) return -EOVERFLOW;
			if (key.id >= 0 && key.id < KEY_MAX)
				memcpy(response.data + size, &registry[key.id], key.len);
			size += key.len;
		}

		response.data_len = size;
	}

	if (request.id == 2690) printf("SSI response result=%u bytes=%u version=%u/%u runtime=%u\n", response.result, response.data_len, response.data[0], response.data[1], runtime_data[request.id] != NULL);
	out_packet.data = malloc(BUFFER_LEN);
	out_packet.data_len = BUFFER_LEN;

	ret = qmi_encode_message(
		&out_packet,
		QMI_RESPONSE,
		SNS_REG_GROUP_MSG_ID,
		txn_id,
		&response,
		sns_reg_group_resp_ei
	);
	if (ret < 0) {
		fprintf(stderr, "Failed to encode response: %d\n", ret);
		goto out;
	}

	ret = qrtr_sendto(sock, packet->node, packet->port, out_packet.data, out_packet.data_len);
	if (ret)
		fprintf(stderr, "Failed to send response: %d\n", ret);

out:
	free(out_packet.data);

	return ret;
}

int main(int argc, const char **argv)
{
	int fd;
	unsigned long *registry;
	int sock;
	int pollfds;
	struct sockaddr_qrtr sq;
	unsigned char buffer[BUFFER_LEN];
	struct qrtr_packet packet;
	struct qmi_header *header;
	int ret;

	setvbuf(stdout, NULL, _IOLBF, 0);
	if (argc == 3 && !strcmp(argv[1], "--binary")) {
        binary_registry = open(argv[2], O_RDONLY);
        if (binary_registry < 0) return 1;
        registry = NULL;
        goto registry_ready;
    }
    fd = open(argc > 1 ? argv[1] : "/etc/sns-reg.d/registry.conf", O_RDONLY);
	if (fd < 0) {
		fprintf(stderr, "Failed to open registry: %s\n", strerror(errno));
		return 1;
	}
	registry = parse_registry(fd);
	close(fd);
	if (!registry) {
		fprintf(stderr, "Failed to parse registry\n");
		return 1;
	}

registry_ready:
	sock = socket(AF_QIPCRTR, SOCK_DGRAM, 0);
	if (sock < 0) {
		fprintf(stderr, "Failed to create QRTR socket: %s\n", strerror(errno));
		return 1;
	}

	ret = qrtr_publish(sock, SNS_REG_QMI_SVC_ID, SNS_REG_QMI_SVC_V1, SNS_REG_QMI_INS_ID);
	if (ret) {
		fprintf(stderr, "Failed to publish service: %d\n", ret);
		return 1;
	}

	while (true) {
		pollfds = qrtr_poll(sock, -1);
		if (!pollfds)
			continue;

		ret = qrtr_recvfrom(
			sock,
			buffer,
			BUFFER_LEN,
			&sq.sq_node,
			&sq.sq_port
		);
		if (ret < 0) {
			fprintf(stderr, "Failed to receive QRTR packet\n");
			continue;
		}

		ret = qrtr_decode(&packet, buffer, ret, &sq);
		if (ret < 0) {
			fprintf(stderr, "Failed to decode QRTR packet\n");
			continue;
		}

		if (packet.type != QRTR_TYPE_DATA)
			continue;

		if (packet.data_len < sizeof(struct qmi_header)) continue;
		header = (struct qmi_header *)packet.data;
		if ((size_t)header->msg_len + sizeof(*header) > packet.data_len) continue;
		packet.data_len = sizeof(*header) + header->msg_len;

		printf("QMI request node=%u port=%u type=%u message=%#x length=%u\n", packet.node, packet.port, header->type, header->msg_id, header->msg_len);
		if (header->msg_id == SNS_REG_GROUP_MSG_ID && header->type == QMI_REQUEST)
			handle_group_request(sock, &packet, registry);
        else if (header->msg_id == 0x5 && header->type == QMI_REQUEST)
            handle_group_write(sock, &packet);
	}

	return 0;
}
