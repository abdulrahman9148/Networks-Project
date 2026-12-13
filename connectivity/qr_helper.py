import argparse
import socket
import qrcode

#Hamza Ayman Shehata, 64-16993, T-20

def get_local_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:  # creates a socket while avoiding info leaks
        sock.settimeout(2.0)                                        # sets timeout to 2 seconds to avoid hanging if the network is unreachable
        sock.connect(("8.8.8.8", 80))                               # attempts to connect to Google's public DNS server to make the host assign a local IP address to the socket
        return sock.getsockname()[0]                                # fetches the local IP address assigned to the socket and returns it

def make_qr(url: str, out_file: str = "connectivity/connect_qr.png") -> None: # this function takes a url and a save destination and saves the qr code generated from the url there
  img = qrcode.make(url)                                                      # generates a qr code from the input url and saves it as var img
  img.save(out_file)                                                          # saves the qr code inside img at the input save destination
  print(f"Saved QR code for {url} -> {out_file}")                             # outputs a message to confirm successful execution of the function

if __name__ == "__main__":                                                  # makes sure this snippet only runs when this file is run directly and not when imported as a module

  # Keep the following in mind while tracing the code:
  # (python perf/qr_helper.py --ip 192.168.1.50 --port 9000 --path /chat) --> 
  # (["perf/qr_helper.py", "--ip", "192.168.1.50", "--port", "9000", "--path", "/chat"])
  
  parser = argparse.ArgumentParser()                                        
  parser.add_argument("--ip", default=None, help="Override detected IP")   
  parser.add_argument("--port", type=int, default=8080)                    
  parser.add_argument("--path", default="/")                              
  args = parser.parse_args()                                                

  ip = args.ip or get_local_ip()                                           
  path = args.path if args.path.startswith("/") else f"/{args.path}"        
  url = f"http://{ip}:{args.port}{path}"                                    
  make_qr(url)                                                              