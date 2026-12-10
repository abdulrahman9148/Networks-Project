import socket

#Hamza Ayman Shehata, 64-16993, T-20

def can_reach(host: str, port: int, timeout: float = 2.0) -> bool:
  try:                                                              # try catch block
    with socket.create_connection((host, port), timeout=timeout):   # attempts to establish a TCP connection to the (host, port) tuple within timeout seconds
      return True
  except OSError:                                                   # catches OS errors if they occur (e.g., if the host is unreachable or the port is closed)
    return False


if __name__ == "__main__":                                          # sanity check dummy code
  host, port = "192.168.1.50", 8080
  print("Reachable:", can_reach(host, port))