"""Local Unix QMP connections shared by both frontends."""
import json
import socket
from pathlib import Path


def _send(stream, command, arguments=None):
    stream.write((json.dumps({'execute': command, 'arguments': arguments or {}}) + '\n').encode())
    while True:
        line = stream.readline()
        if not line:
            raise ConnectionError('QMP connection closed')
        reply = json.loads(line)
        if 'event' not in reply:
            break
    if 'error' in reply:
        raise RuntimeError(reply['error'])
    return reply.get('return')


def query(run, command, arguments=None):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(10)
        connection.connect(str(Path(run) / 'qmp.sock'))
        stream = connection.makefile('rwb', buffering=0)
        if not stream.readline():
            raise ConnectionError('QMP greeting missing')
        _send(stream, 'qmp_capabilities')
        return _send(stream, command, arguments)


class Connection:
    """Reusable QMP connection for periodic readers such as the capture loop.

    One instance is not thread-safe: keep one per reader thread. Transport
    failures close it so the next query reconnects; command errors are raised
    as usual.
    """
    def __init__(self, run):
        self.run = Path(run)
        self.connection = None
        self.stream = None

    def close(self):
        stream, connection = self.stream, self.connection
        self.stream = self.connection = None
        if stream is not None:
            try:
                stream.close()
            except OSError:
                pass
        if connection is not None:
            try:
                connection.close()
            except OSError:
                pass

    def _open(self):
        connection = socket.socket(socket.AF_UNIX)
        try:
            connection.settimeout(10)
            connection.connect(str(self.run / 'qmp.sock'))
            stream = connection.makefile('rwb', buffering=0)
            if not stream.readline():
                raise ConnectionError('QMP greeting missing')
            _send(stream, 'qmp_capabilities')
        except Exception:
            connection.close()
            raise
        self.connection, self.stream = connection, stream

    def query(self, command, arguments=None):
        for attempt in range(2):
            try:
                if self.stream is None:
                    self._open()
                return _send(self.stream, command, arguments)
            except RuntimeError:
                self.close()
                raise
            except (OSError, ConnectionError):
                self.close()
                if attempt:
                    raise
        raise ConnectionError('QMP connection unavailable')
