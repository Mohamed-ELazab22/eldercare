import 'package:dio/dio.dart';

import 'session_manager.dart';

/// Request option: send this request without a token and never refresh for it
/// (login, register, logout).
const skipAuth = 'skipAuth';
const _retried = 'authRetried';

/// Adds `Authorization: Bearer <access token>` to every request, and when the
/// server answers 401 it refreshes the token once and repeats the request.
class AuthInterceptor extends Interceptor {
  AuthInterceptor(this._session, this._dio);

  final SessionManager _session;

  /// The same Dio this interceptor belongs to, used to repeat a request.
  final Dio _dio;

  @override
  void onRequest(RequestOptions options, RequestInterceptorHandler handler) {
    final token = _session.current?.accessToken;
    if (options.extra[skipAuth] != true && token != null) {
      options.headers['Authorization'] = 'Bearer $token';
    }
    handler.next(options);
  }

  @override
  Future<void> onError(
    DioException err,
    ErrorInterceptorHandler handler,
  ) async {
    final request = err.requestOptions;
    final canRetry =
        err.response?.statusCode == 401 &&
        request.extra[skipAuth] != true &&
        request.extra[_retried] != true &&
        _session.current != null;
    if (!canRetry) return handler.next(err);

    // If another request already refreshed while this one was on its way,
    // just use the new token; otherwise refresh (shared, see SessionManager).
    final sentToken = (request.headers['Authorization'] as String?)
        ?.replaceFirst('Bearer ', '');
    var token = _session.current?.accessToken;
    if (token == null || token == sentToken) {
      token = await _session.refreshAccessToken();
    }
    if (token == null) return handler.next(err);

    request.extra[_retried] = true;
    // A FormData (a file upload) can be sent only once; send a fresh copy.
    final data = request.data;
    if (data is FormData) request.data = data.clone();
    try {
      handler.resolve(await _dio.fetch<dynamic>(request));
    } on DioException catch (e) {
      handler.next(e);
    }
  }
}
