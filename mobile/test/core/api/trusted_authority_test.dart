import 'dart:convert';

import 'package:dio/io.dart';
import 'package:eldercare/core/api/api_client.dart';
import 'package:flutter_test/flutter_test.dart';

// The public certificate of a throwaway authority made for this test with
// `python -m app.lan_cert ca`; its private key was never kept.
const _testAuthority = '''
-----BEGIN CERTIFICATE-----
MIIDNDCCAhygAwIBAgIUGLN8/sM0dg0q7Wzg53taRMF2ZNQwDQYJKoZIhvcNAQEL
BQAwIDEeMBwGA1UEAwwVRWxkZXJDYXJlIGRlbW8gTEFOIENBMB4XDTI2MTIyNDA1
MDIzOVoXDTI5MDMyODA1MDIzOVowIDEeMBwGA1UEAwwVRWxkZXJDYXJlIGRlbW8g
TEFOIENBMIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAp6whGgAxzH5C
G++f1MvbeX7Sy5vKI7nY0xokiSl6SrXHP23v96zTHarRjJ7T4x3Xpm9nblkmPu4z
/0UUXNauNJPd54CfwnmKpCIYCedtmHv6PBJu3kwUZtp9Ipwq3Wg0/pqLy8+rvNCi
XhfxZe0TLUKmsWy27Mf216Fm2nY5BNfN45IWidrOyaRyl9t0wklbmnyNBeCAdEaT
u9Ls63POG7Nv/vSYILQ0AiOFDbw/QwzERTIsHYsJpuSZprZ5kH8FlCA+ml6sC2HR
k+GbmqjQ+uiVvh91aYYuBbWZTONRIM3RjdwpFd4sFV+gAj/bAMJc0IkSXfOBHNnT
DGoOaL6UTwIDAQABo2YwZDAdBgNVHQ4EFgQUZ0ig5WpkAC6cWG3WFAzoyv789iYw
HwYDVR0jBBgwFoAUZ0ig5WpkAC6cWG3WFAzoyv789iYwEgYDVR0TAQH/BAgwBgEB
/wIBADAOBgNVHQ8BAf8EBAMCAQYwDQYJKoZIhvcNAQELBQADggEBACqhj+cclIXP
jM85fFFx0MmRK/UhyIqhp7BQEtsEOhwjwPlRk1GLwaMMoTQeLr+3jABlKOgufDv9
bYCSWnPzicJaRwyo0m/6eRXX0xkH8aN5vUBZ4NLbJzpvUkJ2YjJ5d0cEprFMZsvR
DWr55eFPUZ/jjRHvPcHeQVD67LYXJTvuxeia67mKUSGhpmKqCTNSJkVgoKBovuCh
u3J1ALAwoeF0UuaViiNPjsnd5HyrDfqf//gO9r99YCwwqRHjQPc2M8dXth6s+fy6
e/G4yvoYNWaB5ym0iXb8AN1QvJmf46HBODz6F70Xd5cmrYxkzeobm0OEnIq7tSaR
5E7UQp9FmBQ=
-----END CERTIFICATE-----
''';

void main() {
  test('no authority given: the usual HTTP adapter', () {
    expect(trustedAuthorityAdapter(''), isNull);
  });

  test('an authority given: an adapter that trusts only it', () {
    final adapter = trustedAuthorityAdapter(
      base64Encode(utf8.encode(_testAuthority)),
    );
    expect(adapter, isA<IOHttpClientAdapter>());
    expect((adapter! as IOHttpClientAdapter).createHttpClient, isNotNull);
  });

  test('a broken certificate fails at once, not on the first request', () {
    expect(
      () => trustedAuthorityAdapter(base64Encode(utf8.encode('not a cert'))),
      throwsA(anything),
    );
  });
}
