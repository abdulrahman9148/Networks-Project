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
  
  parser = argparse.ArgumentParser()                                        # creates an argument parser object
  parser.add_argument("--ip", default=None, help="Override detected IP")    # defines an optional flag --ip. If someone runs python perf/qr_helper.py --help (or -h), argparse automatically prints the help message "Override detected IP".
  parser.add_argument("--port", type=int, default=8080)                     # defines an optional flag --port and sets the default port number and variable type
  parser.add_argument("--path", default="/")                                # defines an optional string flag --path and sets the default path to "/"
  args = parser.parse_args()                                                # we run the parser to parse the command-line arguments and store them in the variable args

  ip = args.ip or get_local_ip()                                            # if the user provided an IP address via the --ip flag, we use that; otherwise, we call get_local_ip() to detect the local IP address automatically
  path = args.path if args.path.startswith("/") else f"/{args.path}"        # safeguards the path to ensure it starts with a forward slash. If it doesn't, we prepend one to the path.
  url = f"http://{ip}:{args.port}{path}"                                    # creates tthe actual url that will be used to generate the QR code through combining the necessary parameters.
  make_qr(url)                                                              # calls the make_qr function to generate and save the qr code for the constructed URL