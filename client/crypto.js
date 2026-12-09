const ChatCrypto = (() => {
  const encoder = new TextEncoder();
  const decoder = new TextDecoder();

  function toBase64(bytes) {
    let binary = "";
    for (const byte of bytes) binary += String.fromCharCode(byte);
    return btoa(binary);
  }

  function fromBase64(value) {
    const binary = atob(value);
    return Uint8Array.from(binary, (character) => character.charCodeAt(0));
  }

  async function keyFor(passphrase, users) {
    if (!globalThis.crypto || !crypto.subtle) {
      throw new Error("Encryption requires HTTPS or a secure browser context.");
    }
    if (typeof passphrase !== "string" || passphrase.length < 8) {
      throw new Error("Encryption passphrase must be at least 8 characters.");
    }
    const material = await crypto.subtle.importKey(
      "raw",
      encoder.encode(passphrase),
      "PBKDF2",
      false,
      ["deriveKey"]
    );
    return crypto.subtle.deriveKey(
      {
        name: "PBKDF2",
        salt: encoder.encode(`secure-messenger:${[...users].sort().join(":")}`),
        iterations: 100000,
        hash: "SHA-256"
      },
      material,
      { name: "AES-GCM", length: 256 },
      false,
      ["encrypt", "decrypt"]
    );
  }

  async function encrypt(text, passphrase, users) {
    const key = await keyFor(passphrase, users);
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const ciphertext = await crypto.subtle.encrypt(
      { name: "AES-GCM", iv },
      key,
      encoder.encode(text)
    );
    const packed = new Uint8Array(iv.length + ciphertext.byteLength);
    packed.set(iv);
    packed.set(new Uint8Array(ciphertext), iv.length);
    return toBase64(packed);
  }

  async function decrypt(encoded, passphrase, users) {
    try {
      const packed = fromBase64(encoded);
      if (packed.length < 13) throw new Error("Invalid ciphertext");
      const iv = packed.slice(0, 12);
      const ciphertext = packed.slice(12);
      const key = await keyFor(passphrase, users);
      const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv }, key, ciphertext);
      return decoder.decode(plain);
    } catch {
      return "[Wrong encryption passphrase]";
    }
  }

  return { encrypt, decrypt };
})();
