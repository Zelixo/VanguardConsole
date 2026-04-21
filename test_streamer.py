import socket
import ssl
import time
import os

def test_streamer():
    print("Testing streamer connection...")
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        
        secure_sock = context.wrap_socket(sock, server_hostname="localhost")
        secure_sock.connect(("localhost", 5001))
        
        secure_sock.sendall(b"vanguard_secret\n")
        auth_resp = secure_sock.recv(1024).decode()
        print(f"Auth Response: {auth_resp}")
        
        # Trigger a log write
        log_path = "Repack/Server.log"
        print(f"Writing to {log_path}...")
        with open(log_path, "a") as f:
            f.write("Test Log Entry @ " + str(time.time()) + "\n")
        
        print("Waiting for broadcast...")
        secure_sock.settimeout(5)
        data = secure_sock.recv(4096).decode()
        print(f"Received: {data}")
        
        secure_sock.close()
        print("Test passed!")
    except Exception as e:
        print(f"Test failed: {e}")

if __name__ == "__main__":
    test_streamer()
