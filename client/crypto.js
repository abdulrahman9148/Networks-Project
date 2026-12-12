// Encapsulates the browser-side message encryption helpers used by app.js.
const ChatCrypto = (() => {
  const encoder = new TextEncoder();
  const decoder = new TextDecoder();

  // Convert encrypted binary bytes into Base64 text so they can be stored and sent as JSON strings.
  function toBase64(bytes) {
    let binary = "";
    for (const byte of bytes) binary += String.fromCharCode(byte);
    return btoa(binary);
  }

  // Decode a Base64 string back into the bytes expected by the Web Crypto API.
  function fromBase64(value) {
    const binary = atob(value);
    return Uint8Array.from(binary, (character) => character.charCodeAt(0));
  }

  // Report whether this browser has secure randomness and either crypto implementation.
  function isAvailable() {
    return Boolean(
      globalThis.crypto &&
      globalThis.crypto.getRandomValues &&
      (globalThis.crypto.subtle || globalThis.ChatCryptoFallback)
    );
  }

  // Derive a conversation-specific AES-GCM key from the shared passphrase and sorted participant names.
  async function keyFor(passphrase, users) {
    if (!globalThis.crypto || !crypto.subtle) {
      throw new Error("Web Crypto is unavailable in this browser context.");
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

  // Encrypt plain text with a random IV and return a Base64 string containing both the IV and ciphertext.
  async function encrypt(text, passphrase, users) {
    if (!isAvailable()) {
      throw new Error("This browser does not provide secure encryption randomness.");
    }
    if (!crypto.subtle) {
      return toBase64(await globalThis.ChatCryptoFallback.encrypt(text, passphrase, users));
    }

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

  // Decrypt a packed Base64 ciphertext; return a visible placeholder when the passphrase or data is invalid.
  async function decrypt(encoded, passphrase, users) {
    try {
      const packed = fromBase64(encoded);
      if (packed.length < 13) throw new Error("Invalid ciphertext");
      const iv = packed.slice(0, 12);
      const ciphertext = packed.slice(12);
      if (!crypto.subtle) {
        if (!isAvailable()) throw new Error("Encryption is unavailable.");
        return await globalThis.ChatCryptoFallback.decrypt(packed, passphrase, users);
      }
      const key = await keyFor(passphrase, users);
      const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv }, key, ciphertext);
      return decoder.decode(plain);
    } catch {
      return "[Wrong encryption passphrase]";
    }
  }

  // Export the encrypt and decrypt operations as the public ChatCrypto API.
  return { encrypt, decrypt, isAvailable };
})();
