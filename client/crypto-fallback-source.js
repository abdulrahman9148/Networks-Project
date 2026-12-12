import { gcm } from "@noble/ciphers/aes.js";
import { pbkdf2Async } from "@noble/hashes/pbkdf2";
import { sha256 } from "@noble/hashes/sha2";
import { utf8ToBytes } from "@noble/hashes/utils";

const ITERATIONS = 100000;
const IV_LENGTH = 12;

// Derive the same conversation key as the Web Crypto implementation.
async function keyFor(passphrase, users) {
  if (typeof passphrase !== "string" || passphrase.length < 8) {
    throw new Error("Encryption passphrase must be at least 8 characters.");
  }
  const salt = `secure-messenger:${[...users].sort().join(":")}`;
  return pbkdf2Async(sha256, utf8ToBytes(passphrase), utf8ToBytes(salt), {
    c: ITERATIONS,
    dkLen: 32
  });
}

// Encrypt text with AES-GCM and pack the random IV before its ciphertext.
export async function encrypt(text, passphrase, users) {
  const iv = globalThis.crypto.getRandomValues(new Uint8Array(IV_LENGTH));
  const key = await keyFor(passphrase, users);
  const ciphertext = gcm(key, iv).encrypt(utf8ToBytes(text));
  const packed = new Uint8Array(iv.length + ciphertext.length);
  packed.set(iv);
  packed.set(ciphertext, iv.length);
  return packed;
}

// Decrypt a packed IV and AES-GCM ciphertext using the shared passphrase.
export async function decrypt(packed, passphrase, users) {
  if (packed.length < IV_LENGTH + 1) throw new Error("Invalid ciphertext");
  const iv = packed.slice(0, IV_LENGTH);
  const ciphertext = packed.slice(IV_LENGTH);
  const key = await keyFor(passphrase, users);
  const plaintext = gcm(key, iv).decrypt(ciphertext);
  return new TextDecoder().decode(plaintext);
}
