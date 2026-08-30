import 'dart:convert';
import 'package:cryptography/cryptography.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'api.dart';

/// End-to-end encryption for couple chat (spec section 6).
///
/// Uses the audited `cryptography` package — NO invented crypto:
///   • X25519 ECDH key agreement (device keypair, private key never leaves
///     the device — stored only in local secure preferences)
///   • HKDF-SHA256 to derive a 256-bit session key from the shared secret
///   • AES-256-GCM authenticated encryption per message (fresh nonce each)
///
/// Envelope format stored on the server (opaque ciphertext):
///   base64(nonce) + "." + base64(ciphertext) + "." + base64(mac)
class E2eeService {
  static final _x25519 = X25519();
  static final _aes = AesGcm.with256bits();
  static final _hkdf = Hkdf(hmac: Hmac.sha256(), outputLength: 32);

  SimpleKeyPair? _keyPair;
  String? _publicKeyB64;
  SecretKey? _sessionKey; // derived with partner's public key
  String? _partnerPubB64;
  int _keyVersion = 1;
  static const _secure = FlutterSecureStorage();
  bool get ready => _sessionKey != null;
  String? get publicKeyB64 => _publicKeyB64;

  /// Load (or generate once) this device's X25519 keypair.
  Future<void> init() async {
    final stored = await _secure.read(key: 'e2ee_private_key');
    final version = int.tryParse(await _secure.read(key: 'e2ee_key_version') ?? '1') ?? 1;
    _keyVersion = version;
    if (stored != null) {
      final priv = base64Decode(stored);
      _keyPair = await _x25519.newKeyPairFromSeed(priv);
    } else {
      _keyPair = await _x25519.newKeyPair();
      final privBytes = await _keyPair!.extractPrivateKeyBytes();
      await _secure.write(key: 'e2ee_private_key', value: base64Encode(privBytes));
      await _secure.write(key: 'e2ee_key_version', value: '1');
    }
    final pub = await _keyPair!.extractPublicKey();
    _publicKeyB64 = base64Encode(pub.bytes);
  }

  /// Register our public key with the server and fetch the partner's.
  /// Returns true when an E2EE session is established.
  Future<bool> establishSession() async {
    if (_keyPair == null) await init();
    try {
      var deviceId = await _secure.read(key: 'e2ee_device_id');
      if (deviceId == null) {
        deviceId = DateTime.now().microsecondsSinceEpoch.toRadixString(36);
        await _secure.write(key: 'e2ee_device_id', value: deviceId);
      }
      await Api.post('/chat/keys', {
        'device_id': deviceId,
        'public_key': _publicKeyB64,
        'algorithm': 'x25519-hkdf-aes256gcm-v2',
        'key_version': _keyVersion,
      });
      final data = await Api.get('/chat/keys/partner');
      final keys = List<Map<String, dynamic>>.from(data['keys']);
      if (keys.isEmpty) return false;
      await _deriveSession(keys.first['public_key'] as String);
      return true;
    } catch (_) {
      return false;
    }
  }

  Future<void> _deriveSession(String partnerPubB64) async {
    if (_partnerPubB64 == partnerPubB64 && _sessionKey != null) return;
    final partnerPub = SimplePublicKey(base64Decode(partnerPubB64),
        type: KeyPairType.x25519);
    final shared = await _x25519.sharedSecretKey(
        keyPair: _keyPair!, remotePublicKey: partnerPub);
    // HKDF with a fixed app-scoped info string; nonce freshness comes from
    // per-message random nonces in AES-GCM.
    _sessionKey = await _hkdf.deriveKey(
      secretKey: shared,
      info: utf8.encode('snickylink-chat-v2-key-$_keyVersion'),
      nonce: const [],
    );
    _partnerPubB64 = partnerPubB64;
  }

  /// Derive a decryption session from a message's sender public key
  /// (handles partner key rotation transparently).
  Future<void> ensureSessionFor(String senderPubB64) async {
    if (senderPubB64.isEmpty || senderPubB64 == _publicKeyB64) return;
    await _deriveSession(senderPubB64);
  }

  /// Rotate the device key. Old ciphertext remains decryptable only while the
  /// old session is retained by the app; the new public key is registered.
  Future<void> rotateKey() async {
    _keyVersion += 1;
    _keyPair = await _x25519.newKeyPair();
    final priv = await _keyPair!.extractPrivateKeyBytes();
    final pub = await _keyPair!.extractPublicKey();
    _publicKeyB64 = base64Encode(pub.bytes);
    await _secure.write(key: 'e2ee_private_key', value: base64Encode(priv));
    await _secure.write(key: 'e2ee_key_version', value: '$_keyVersion');
    _sessionKey = null;
    _partnerPubB64 = null;
    await establishSession();
  }

  Future<String> encrypt(String plaintext) async {
    final key = _sessionKey;
    if (key == null) throw StateError('E2EE session not established');
    final nonce = _aes.newNonce();
    final box = await _aes.encrypt(utf8.encode(plaintext),
        secretKey: key, nonce: nonce);
    return '${base64Encode(box.nonce)}.'
        '${base64Encode(box.cipherText)}.'
        '${base64Encode(box.mac.bytes)}';
  }

  Future<String?> decrypt(String envelope, {String? senderPubB64}) async {
    try {
      // our own messages were encrypted with the session derived from the
      // PARTNER key; the partner's messages carry THEIR public key.
      if (senderPubB64 != null && senderPubB64.isNotEmpty &&
          senderPubB64 != _publicKeyB64) {
        await ensureSessionFor(senderPubB64);
      }
      final key = _sessionKey;
      if (key == null) return null;
      final parts = envelope.split('.');
      if (parts.length != 3) return null;
      final box = SecretBox(base64Decode(parts[1]),
          nonce: base64Decode(parts[0]), mac: Mac(base64Decode(parts[2])));
      final clear = await _aes.decrypt(box, secretKey: key);
      return utf8.decode(clear);
    } catch (_) {
      return null; // wrong key/tampered — show placeholder, never crash
    }
  }
}
