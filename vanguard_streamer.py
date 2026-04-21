import os
import time
import socket
import ssl
import threading
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
from datetime import datetime

# Configuration
LOG_FILE_PATH = "Repack/Server.log"
PORT = 5001
PASSWORD = "vanguard_secret" 
CERT_FILE = "streamer.crt"
KEY_FILE = "streamer.key"

def generate_self_signed_cert():
    """Generates a self-signed certificate if not present (requires OpenSSL or cryptography).
    For this implementation, we assume the user will provide them or we use a fallback approach.
    Since we can't easily run openssl here if not installed, we'll check for its existence.
    """
    if not os.path.exists(CERT_FILE) or not os.path.exists(KEY_FILE):
        print("SSL Certificates not found.")
        print("Please generate 'streamer.crt' and 'streamer.key' using OpenSSL:")
        print(f"openssl req -new -newkey rsa:2048 -days 365 -nodes -x509 -keyout {KEY_FILE} -out {CERT_FILE}")
        # We will proceed but the server will fail to start until certs are provided.

class LogTailer(FileSystemEventHandler):
    def __init__(self, file_path, callback):
        self.file_path = os.path.abspath(file_path)
        self.callback = callback
        self.last_position = self._get_file_size()
        print(f"Monitoring {self.file_path} starting from position {self.last_position}")

    def _get_file_size(self):
        try:
            return os.path.getsize(self.file_path)
        except FileNotFoundError:
            return 0

    def on_modified(self, event):
        if event.src_path == self.file_path:
            self._read_new_lines()

    def on_created(self, event):
        if event.src_path == self.file_path:
            print(f"Log file {self.file_path} created/rotated.")
            self.last_position = 0
            self._read_new_lines()

    def _read_new_lines(self):
        try:
            with open(self.file_path, 'r', encoding='utf-8', errors='ignore') as f:
                f.seek(self.last_position)
                lines = f.readlines()
                self.last_position = f.tell()
                if lines:
                    content = "".join(lines)
                    self.callback(content)
        except Exception as e:
            print(f"Error reading log: {e}")

class SecureStreamer:
    def __init__(self, host='0.0.0.0', port=PORT):
        self.host = host
        self.port = port
        self.clients = []
        self.lock = threading.Lock()

    def start(self):
        if not os.path.exists(CERT_FILE) or not os.path.exists(KEY_FILE):
            print("CRITICAL: SSL certificates missing. Streamer cannot start securely.")
            return

        context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        context.load_cert_chain(certfile=CERT_FILE, keyfile=KEY_FILE)

        server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_socket.bind((self.host, self.port))
        server_socket.listen(5)
        print(f"[{datetime.now()}] Streamer listening on {self.host}:{self.port}...")

        while True:
            try:
                client_socket, addr = server_socket.accept()
                threading.Thread(target=self.accept_secure_client, args=(client_socket, addr, context)).start()
            except Exception as e:
                print(f"Accept error: {e}")

    def accept_secure_client(self, client_socket, addr, context):
        try:
            secure_client = context.wrap_socket(client_socket, server_side=True)
            self.handle_client(secure_client, addr)
        except Exception as e:
            print(f"SSL Handshake failed with {addr}: {e}")
            client_socket.close()

    def handle_client(self, client_socket, addr):
        print(f"Client connected: {addr}")
        try:
            client_socket.settimeout(10)
            data = client_socket.recv(1024).decode().strip()
            if data != PASSWORD:
                print(f"Auth failed for {addr}")
                client_socket.sendall(b"AUTH_FAILED\n")
                return
            
            client_socket.sendall(b"AUTH_SUCCESS\n")
            client_socket.settimeout(None)
            
            with self.lock:
                self.clients.append(client_socket)
            
            # Keep alive loop - wait for client to close
            while True:
                # Read dummy data to detect disconnect
                try:
                    if not client_socket.recv(1024):
                        break
                except (socket.timeout, ConnectionResetError):
                    break
        except Exception as e:
            print(f"Client {addr} error: {e}")
        finally:
            with self.lock:
                if client_socket in self.clients:
                    self.clients.remove(client_socket)
            client_socket.close()
            print(f"Client disconnected: {addr}")

    def broadcast(self, message):
        if not message:
            return
        with self.lock:
            disconnected_clients = []
            for client in self.clients:
                try:
                    client.sendall(message.encode('utf-8'))
                except Exception:
                    disconnected_clients.append(client)
            for client in disconnected_clients:
                if client in self.clients:
                    self.clients.remove(client)

def start_streamer():
    generate_self_signed_cert()
    streamer = SecureStreamer()
    
    def on_log_update(content):
        streamer.broadcast(content)

    event_handler = LogTailer(LOG_FILE_PATH, on_log_update)
    observer = Observer()
    log_dir = os.path.dirname(os.path.abspath(LOG_FILE_PATH))
    if not os.path.exists(log_dir):
        os.makedirs(log_dir)
        
    observer.schedule(event_handler, path=log_dir, recursive=False)
    observer.start()

    try:
        streamer.start()
    except KeyboardInterrupt:
        observer.stop()
    except Exception as e:
        print(f"Streamer server error: {e}")
        observer.stop()
    observer.join()

if __name__ == "__main__":
    start_streamer()
