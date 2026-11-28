import pytest
from leap_web_control.safety import ControlLease


def test_owner_timeout_and_generation_change():
    out = []; c = ControlLease(lambda *v: out.append(v))
    with pytest.raises(ValueError): c.acquire('a', 0, False, 'boot1')
    lease = c.acquire('a', 1, True, 'boot1')
    with pytest.raises(ValueError): c.acquire('b', 1.1, True, 'boot1')
    with pytest.raises(ValueError): c.command('b', lease, .1, .2, 1.1)
    c.command('a', lease, 100, -100, 1.1)
    assert out[-1] == (.15, -.6)
    c.tick(1.401, True, 'boot1')
    assert c.owner is None and out[-1] == (0., 0.)
    lease = c.acquire('b', 2, True, 'boot1')
    c.command('b', lease, .1, 0., 2.1)
    c.tick(2.15, True, 'boot2')
    assert c.owner is None and out[-1] == (0., 0.)


def test_invalid_command_revokes_owner():
    c = ControlLease(lambda *v: None)
    lease = c.acquire('a', 0, True, 'boot')
    with pytest.raises(ValueError): c.command('a', lease, float('nan'), 0., .1)
    assert c.owner is None


def test_slow_zero_speed_acquire_and_unchanged_moving_timeout():
    out = []; c = ControlLease(lambda *v: out.append(v))
    lease = c.acquire('phone', 0., True, 'boot')
    c.tick(.4, True, 'boot')
    assert c.owner == 'phone' and out[-1] == (0., 0.)
    c.command('phone', lease, .15, 0., .45)
    c.tick(.74, True, 'boot')
    assert c.owner == 'phone'
    c.tick(.751, True, 'boot')
    assert c.owner is None and out[-1] == (0., 0.)
    c.acquire('phone', 1., True, 'boot')
    c.tick(2.001, True, 'boot')
    assert c.owner is None and out[-1] == (0., 0.)
