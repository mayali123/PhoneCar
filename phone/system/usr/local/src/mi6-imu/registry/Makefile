CC ?= cc
CFLAGS ?= -O2 -Wall -Wextra
sns-reg: main.c map.c qmi/sns_reg.c map.h qmi/sns_reg.h
	$(CC) $(CFLAGS) main.c map.c qmi/sns_reg.c -lqrtr -o $@
clean:
	rm -f sns-reg
