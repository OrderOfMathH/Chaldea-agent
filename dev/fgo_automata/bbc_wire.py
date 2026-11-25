"""Offline BBC bridge protocol inspection. No sockets, processes or device APIs.

Protocol reference: MaaFgo@9399e82 bbcdll/bbc_tcp_server.py
CommandDispatcher / ClientHandler. See research/reuse_20261020 and its license.
This is a project implementation of the wire format, not a BBC Battle engine.
"""
from copy import deepcopy
import json
import struct

MAX_MESSAGE = 65535
COMMANDS = (
    'connect_mumu', 'connect_ld', 'connect_adb', 'disconnect', 'get_connection',
    'load_config', 'save_config', 'get_config', 'set_apple_type', 'set_run_times',
    'set_battle_type', 'get_settings', 'start_battle', 'stop_battle',
    'pause_battle', 'resume_battle', 'get_status', 'get_ui_status',
    'get_popups', 'popup_response', 'wait_for_popup',
)


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key: ' + key)
        result[key] = value
    return result


def _nonfinite(value):
    raise ValueError('Non-finite JSON number: ' + value)


def encode_message(message):
    if not isinstance(message, dict):
        raise ValueError('BBC message must be an object')
    data = json.dumps(message, ensure_ascii=False, allow_nan=False,
                      separators=(',', ':')).encode('utf-8')
    if not 0 < len(data) <= MAX_MESSAGE:
        raise ValueError('BBC message exceeds 65535 bytes')
    return struct.pack('>I', len(data)) + data


class MessageDecoder:
    """Incremental bounded decoder; corrupt/truncated streams are not reusable."""
    def __init__(self):
        self.buffer = bytearray()
        self.closed = False

    def feed(self, chunk):
        if self.closed:
            raise ValueError('Decoder closed; start a new stream')
        if not isinstance(chunk, (bytes, bytearray)) or len(chunk) > 1024 * 1024:
            self.close()
            raise ValueError('Expected a byte chunk of at most 1 MiB')
        self.buffer.extend(chunk)
        messages = []
        try:
            while len(self.buffer) >= 4:
                length = struct.unpack('>I', self.buffer[:4])[0]
                if not 0 < length <= MAX_MESSAGE:
                    raise ValueError('Invalid BBC frame length')
                if len(self.buffer) < length + 4:
                    break
                data = bytes(self.buffer[4:4+length])
                del self.buffer[:4+length]
                value = json.loads(data.decode('utf-8'), object_pairs_hook=_pairs,
                                   parse_constant=_nonfinite)
                if not isinstance(value, dict):
                    raise ValueError('BBC reply must be an object')
                messages.append(value)
        except (ValueError, UnicodeError, RecursionError) as exc:
            self.close()
            raise ValueError('Invalid BBC JSON frame: ' + str(exc))
        return messages

    def finish(self):
        truncated = bool(self.buffer)
        self.close()
        if truncated:
            raise ValueError('Truncated BBC frame')

    def close(self):
        self.closed = True
        self.buffer.clear()


def review_reply(command, payload):
    """Whole-task receipt only; even success/running never proves skill effects."""
    if command not in COMMANDS or not isinstance(payload, dict):
        raise ValueError('Unknown command or invalid reply')
    status = 'unknown'
    if payload.get('success') is False:
        status = 'rejected'
    elif payload.get('success') is True:
        status = 'returned'
        if command in ('start_battle', 'get_ui_status'):
            if payload.get('device_running') is True:
                status = 'running_reported'
            elif payload.get('start_status') in ('scheduled', 'dispatched', 'failed', 'cancelled'):
                status = payload['start_status']
    return dict(command=command, status=status, payload=deepcopy(payload),
                effect_confirmed=False, game_closed_confirmed=False,
                request_id_supported=False, device_dispatch=False)


class RecordedConversation:
    """Single-flight OFFLINE transcript verifier, never sends the encoded bytes.

    Local IDs are diagnostic only: the server does not echo them. An uncertain
    timeout closes this transcript permanently; create a new connection scope.
    """
    def __init__(self):
        self.decoder = MessageDecoder()
        self.pending = None
        self.counter = 0
        self.closed = False

    def begin(self, command, args=None):
        if self.closed or self.pending is not None:
            raise ValueError('Closed or already awaiting a reply')
        if command not in COMMANDS or command in ('pause_battle', 'resume_battle'):
            raise ValueError('Unsupported BBC command')
        if args is None:
            args = {}
        if not isinstance(args, dict):
            raise ValueError('Command args must be an object')
        encoded = encode_message(dict(cmd=command, args=args))
        self.counter += 1
        self.pending = (self.counter, command)
        return dict(local_request_id=self.counter, encoded=encoded, device_dispatch=False)

    def feed_reply(self, chunk):
        if self.closed or self.pending is None:
            self.abort()
            raise ValueError('Unsolicited reply or closed conversation')
        try:
            replies = self.decoder.feed(chunk)
            if not replies:
                return None
            # Multiple/partial extra replies cannot safely be assigned: no wire ID.
            if len(replies) != 1 or self.decoder.buffer:
                raise ValueError('Ambiguous BBC replies; new connection required')
            local_id, command = self.pending
            result = review_reply(command, replies[0])
            result['local_request_id'] = local_id
            self.pending = None
            return result
        except ValueError:
            self.abort()
            raise

    def abort(self):
        self.closed = True
        self.pending = None
        self.decoder.close()
