import base64
import hashlib
import json
import os
import socket
import struct
import threading
from pathlib import Path
from urllib.parse import unquote

HOST = os.getenv('CHAT_HOST', '127.0.0.1')
PORT = int(os.getenv('CHAT_PORT', '5000'))
WEB_SOCKET_MAGIC = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
BASE_DIR = Path(__file__).resolve().parent
BROWSER_DIR = BASE_DIR / 'browser'
MIME_TYPES = {
    '.html': 'text/html; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.js': 'application/javascript; charset=utf-8',
}

clients = []
clients_lock = threading.Lock()


def make_http_response(body, status='200 OK', content_type='text/html; charset=utf-8'):
    encoded = body.encode('utf-8')
    headers = [
        f'HTTP/1.1 {status}',
        f'Content-Type: {content_type}',
        f'Content-Length: {len(encoded)}',
        'Connection: close',
        '',
        '',
    ]
    return '\r\n'.join(headers).encode('utf-8') + encoded


def read_browser_file(path):
    if path == '/':
        path = '/index.html'

    relative_path = unquote(path).lstrip('/')
    file_path = (BROWSER_DIR / relative_path).resolve()

    if BROWSER_DIR.resolve() not in file_path.parents and file_path != BROWSER_DIR.resolve():
        return None, None
    if not file_path.is_file():
        return None, None

    content_type = MIME_TYPES.get(file_path.suffix.lower(), 'text/plain; charset=utf-8')
    return file_path.read_text(encoding='utf-8'), content_type


def parse_headers(request):
    lines = request.split('\r\n')
    request_line = lines[0]
    headers = {}

    for line in lines[1:]:
        if not line:
            continue
        name, _, value = line.partition(':')
        headers[name.lower()] = value.strip()

    return request_line, headers


def send_ws_message(client, payload):
    data = json.dumps(payload).encode('utf-8')
    header = bytearray([0x81])
    length = len(data)

    if length < 126:
        header.append(length)
    elif length < 65536:
        header.append(126)
        header.extend(struct.pack('!H', length))
    else:
        header.append(127)
        header.extend(struct.pack('!Q', length))

    client.sendall(header + data)


def read_exact(client, size):
    data = b''

    while len(data) < size:
        chunk = client.recv(size - len(data))
        if not chunk:
            return b''
        data += chunk

    return data


def receive_ws_message(client):
    header = read_exact(client, 2)
    if not header:
        return None

    first_byte, second_byte = header
    opcode = first_byte & 0x0f
    masked = second_byte & 0x80
    length = second_byte & 0x7f

    if opcode == 0x8:
        return None
    if opcode != 0x1 or not masked:
        return None

    if length == 126:
        length = struct.unpack('!H', read_exact(client, 2))[0]
    elif length == 127:
        length = struct.unpack('!Q', read_exact(client, 8))[0]

    mask = read_exact(client, 4)
    payload = read_exact(client, length)
    if not mask or not payload:
        return None

    decoded = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    return decoded.decode('utf-8')


def broadcast(payload):
    with clients_lock:
        snapshot = list(clients)

    for client_info in snapshot:
        try:
            send_ws_message(client_info['socket'], payload)
        except OSError:
            remove_client(client_info)


def remove_client(client_info):
    username = client_info.get('username')

    with clients_lock:
        if client_info in clients:
            clients.remove(client_info)

    try:
        client_info['socket'].close()
    except OSError:
        pass

    if username:
        broadcast({'type': 'system', 'message': f'{username} left the chat.'})
        print(f'{username} left the chat.')


def websocket_handshake(client, headers):
    key = headers.get('sec-websocket-key', '')
    accept = base64.b64encode(
        hashlib.sha1((key + WEB_SOCKET_MAGIC).encode('utf-8')).digest()
    ).decode('utf-8')
    response = [
        'HTTP/1.1 101 Switching Protocols',
        'Upgrade: websocket',
        'Connection: Upgrade',
        f'Sec-WebSocket-Accept: {accept}',
        '',
        '',
    ]
    client.sendall('\r\n'.join(response).encode('utf-8'))


def handle_websocket(client, headers):
    websocket_handshake(client, headers)
    client_info = {'socket': client, 'username': None}

    with clients_lock:
        clients.append(client_info)

    while True:
        raw_message = receive_ws_message(client)
        if raw_message is None:
            break

        try:
            payload = json.loads(raw_message)
        except json.JSONDecodeError:
            continue

        if payload.get('type') == 'join':
            username = str(payload.get('username', '')).strip()[:24]
            if not username:
                continue

            client_info['username'] = username
            broadcast({'type': 'system', 'message': f'{username} joined the chat.'})
            print(f'{username} joined the chat.')
        elif payload.get('type') == 'message' and client_info.get('username'):
            message = str(payload.get('message', '')).strip()[:500]
            if not message:
                continue

            chat_message = {
                'type': 'message',
                'username': client_info['username'],
                'message': message,
            }
            broadcast(chat_message)
            print(f"{client_info['username']}: {message}")

    remove_client(client_info)


def handle_client(client, address):
    try:
        request = client.recv(4096).decode('utf-8', errors='replace')
        if not request:
            client.close()
            return

        request_line, headers = parse_headers(request)
        path = request_line.split(' ')[1] if ' ' in request_line else '/'

        if headers.get('upgrade', '').lower() == 'websocket' and path == '/ws':
            handle_websocket(client, headers)
            return

        body, content_type = read_browser_file(path)
        if body is not None:
            client.sendall(make_http_response(body, content_type=content_type))
        else:
            client.sendall(make_http_response('Not found', '404 Not Found', 'text/plain; charset=utf-8'))
    except OSError as error:
        print(f'Connection error from {address}: {error}')
    finally:
        try:
            client.close()
        except OSError:
            pass


def main():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    try:
        server.bind((HOST, PORT))
    except OSError as error:
        print(f'Error binding the socket to {HOST}:{PORT}: {error}')
        return

    server.listen(20)
    print(f'Chat UI is running at http://{HOST}:{PORT}')

    while True:
        client, address = server.accept()
        thread = threading.Thread(target=handle_client, args=(client, address), daemon=True)
        thread.start()


if __name__ == '__main__':
    main()
