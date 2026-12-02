"""Exercise the serial read loop without opening a device or starting a thread."""
import itertools
import tracemalloc

import pytest

from pypilot import imuserial


LEGACY = b'1,0,0,1,0,0,0,30,0,40\n'
TIMESTAMPED = b'2,10000,0,0,1,0,0,0,30,0,40\r\n'


def read_chunks(monkeypatch, chunks):
    reader = imuserial.IMUSerialReader('unused')
    chunks = iter(chunks)

    class SerialInput:
        closed = False

        def read(self, size):
            try:
                chunk = next(chunks)
                assert len(chunk) <= size
                return chunk
            except StopIteration:
                reader._running = False
                return b''

        def close(self):
            self.closed = True

    stream = SerialInput()
    monkeypatch.setattr(imuserial.serial, 'Serial', lambda *a, **kw: stream)
    reader._running = True
    reader._process()
    assert stream.closed
    assert not reader.error()
    return reader.drain()


def test_unterminated_stream_uses_bounded_memory(monkeypatch):
    # Reuse one 512-byte chunk so the input fixture itself stays constant-size.
    chunks = itertools.chain(itertools.repeat(b'x' * 512, 2048), [b'\n', LEGACY])
    tracemalloc.start()
    try:
        samples = read_chunks(monkeypatch, chunks)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert len(samples) == 1
    assert peak < 128 * 1024, 'reader retained unterminated input: %d bytes' % peak


def test_discard_entire_oversized_line_not_just_its_prefix(monkeypatch):
    # Whitespace is valid to strip; retaining only the suffix would turn this
    # oversized frame into an accepted sample instead of dropping the frame.
    samples = read_chunks(monkeypatch, [b' ' * 512] * 4 + [LEGACY, TIMESTAMPED])
    assert len(samples) == 1


@pytest.mark.parametrize('chunks', [
    [LEGACY + TIMESTAMPED],
    [bytes([byte]) for byte in LEGACY + TIMESTAMPED],
    [LEGACY[:5], LEGACY[5:] + TIMESTAMPED[:9], TIMESTAMPED[9:]],
])
def test_valid_frames_survive_chunk_boundaries(monkeypatch, chunks):
    samples = read_chunks(monkeypatch, chunks)
    assert len(samples) == 2
    assert all(sample[:9] == (0., 0., 0., 0., 0., 1., 30., 0., 40.) for sample in samples)


def test_recovery_after_long_line_in_same_read(monkeypatch):
    samples = read_chunks(monkeypatch, [b'x' * 512] * 4 + [b'\n' + LEGACY])
    assert len(samples) == 1
