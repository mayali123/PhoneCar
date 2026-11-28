"""ROS-independent single-owner lease and command freshness policy."""
import secrets
from leap_serial_bridge.control import bounded_velocity


class ControlLease:
    def __init__(self, publish, max_linear=.15, max_angular=.6, timeout=.3):
        self.publish = publish
        self.max_linear, self.max_angular, self.timeout = max_linear, max_angular, timeout
        self.owner = self.lease = self.generation = None
        self.updated = 0.
        self.command_received = False
        # Acquiring is a zero-speed handshake, not evidence that commands are flowing.
        self.acquire_timeout = 1.
        self.velocity = (0., 0.)
        self.reason = '等待自动连接'

    def release(self, reason):
        self.owner = self.lease = None
        self.velocity = (0., 0.)
        self.command_received = False
        self.reason = reason
        self.publish(0., 0.)

    def acquire(self, client, now, ready, generation):
        if not ready:
            raise ValueError('小车未就绪')
        if self.owner is not None:
            raise ValueError('已有页面正在控制')
        self.owner, self.lease, self.generation = client, secrets.token_urlsafe(18), generation
        self.updated, self.velocity = now, (0., 0.)
        self.command_received = False
        self.reason = '控制已连接，松手回中'
        self.publish(0., 0.)
        return self.lease

    def command(self, client, lease, linear, angular, now):
        if client != self.owner or lease != self.lease or self.owner is None:
            raise ValueError('控制权已失效，正在自动连接')
        if now-self.updated >= self.deadline_interval:
            self.release('操作超时，已停止')
            raise ValueError(self.reason)
        try:
            self.velocity = bounded_velocity(linear, angular, self.max_linear, self.max_angular)
        except ValueError:
            self.release('速度指令无效，已停止')
            raise
        self.updated = now
        self.command_received = True
        self.publish(*self.velocity)

    @property
    def deadline_interval(self):
        return self.timeout if self.command_received else self.acquire_timeout

    def tick(self, now, ready, generation):
        if self.owner is not None:
            if not ready or generation != self.generation:
                self.release('小车连接变化，已停止')
            elif now-self.updated >= self.deadline_interval:
                self.release('操作超时，已停止')
        if self.owner is None:
            # Keep the downstream watchdog at zero even when the page is absent.
            self.publish(0., 0.)
