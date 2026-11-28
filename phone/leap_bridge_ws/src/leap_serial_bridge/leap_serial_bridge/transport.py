"""Exclusive POSIX serial input/output; restore settings on disconnect/exit."""
import fcntl
import os
import termios


class SerialInput:
    def __init__(self, device, baud, writable=False):
        self.fd = None
        self.old = None
        self.exclusive = False
        baud_constant = getattr(termios, 'B' + str(baud))
        self.fd = os.open(device, (os.O_RDWR if writable else os.O_RDONLY) | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.ioctl(self.fd, termios.TIOCEXCL)
            self.exclusive = True
            self.old = termios.tcgetattr(self.fd)
            settings = termios.tcgetattr(self.fd)
            settings[0] = settings[1] = settings[3] = 0
            settings[2] = termios.CLOCAL | termios.CREAD | termios.CS8
            settings[4] = settings[5] = baud_constant
            settings[6][termios.VMIN] = 1
            settings[6][termios.VTIME] = 0
            termios.tcsetattr(self.fd, termios.TCSANOW, settings)
            termios.tcflush(self.fd, termios.TCIFLUSH)
        except BaseException:
            self.close()
            raise

    def read(self):
        try:
            data = os.read(self.fd, 8192)
        except BlockingIOError:
            return b''
        if not data:
            raise OSError('Serial device disconnected')
        return data

    def close(self):
        if self.fd is None:
            return
        try:
            if self.old is not None:
                termios.tcsetattr(self.fd, termios.TCSANOW, self.old)
        except (OSError, termios.error):
            pass
        finally:
            if self.exclusive:
                try:
                    fcntl.ioctl(self.fd, termios.TIOCNXCL)
                except OSError:
                    pass
            os.close(self.fd)
            self.fd = None

    def write(self, data):
        try:
            return os.write(self.fd, data)
        except BlockingIOError:
            return 0


class SerialOutput:
    """At most one unfinished frame plus one replaceable latest command.

    An unfinished frame is never spliced with a newer packet. A stalled writer
    is disconnected after 100 ms rather than replaying a backlog later.
    """
    def __init__(self):
        self.pending = b''
        self.latest = b''
        self.started = None

    def queue(self, packet):
        self.latest = packet

    def pump(self, port, now):
        if self.started is not None and now - self.started >= .1:
            raise OSError('Serial write stalled for 100 ms')
        for _ in range(2):
            if not self.pending:
                self.pending, self.latest = self.latest, b''
                self.started = now if self.pending else None
            if not self.pending:
                return
            sent = port.write(self.pending)
            self.pending = self.pending[sent:]
            if self.pending:
                return
            self.started = None
