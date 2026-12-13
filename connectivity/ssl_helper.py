import ssl

# Hamza Ayman Shehata, 64-16993, T-20

def build_ssl_context(ca_file: str | None, insecure: bool = False) -> ssl.SSLContext | bool:
    if insecure:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx

    if ca_file:
        ctx = ssl.create_default_context(cafile=ca_file)
        # Self-signed dev certs often omit IP SANs for LAN addresses like 192.168.1.3
        ctx.check_hostname = False
        return ctx

    return True