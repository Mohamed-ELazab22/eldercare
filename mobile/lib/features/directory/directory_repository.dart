import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';

/// One entry of the physiotherapist directory. The backend sends no email.
class PhysiotherapistEntry {
  const PhysiotherapistEntry({
    required this.userId,
    required this.fullName,
    required this.specialty,
    required this.demoInstitution,
    required this.isDemoAccount,
  });

  final String userId;
  final String fullName;
  final String specialty;
  final String demoInstitution;
  final bool isDemoAccount;

  factory PhysiotherapistEntry.fromJson(Map<String, dynamic> json) =>
      PhysiotherapistEntry(
        userId: json['user_id'] as String,
        fullName: json['full_name'] as String,
        specialty: json['specialty'] as String,
        demoInstitution: json['demo_institution'] as String,
        isDemoAccount: json['is_demo_account'] as bool,
      );
}

class DirectoryPage {
  const DirectoryPage(this.items, this.total);
  final List<PhysiotherapistEntry> items;

  /// How many entries match in total (for "Show more").
  final int total;
}

class DirectoryRepository {
  DirectoryRepository(this._dio);

  final Dio _dio;

  static const pageSize = 20;

  /// FR-010: active physiotherapists with a completed profile (doctors only).
  Future<DirectoryPage> search({
    String? query,
    String? specialty,
    int offset = 0,
  }) => callApi(() async {
    final response = await _dio.get<Map<String, dynamic>>(
      '/physiotherapists',
      queryParameters: {
        if (query != null && query.isNotEmpty) 'q': query,
        // `?specialty`: the key is left out when specialty is null.
        'specialty': ?specialty,
        'limit': pageSize,
        'offset': offset,
      },
    );
    final data = response.data!;
    return DirectoryPage([
      for (final item in data['items'] as List)
        PhysiotherapistEntry.fromJson(item as Map<String, dynamic>),
    ], data['total'] as int);
  });
}

final directoryRepositoryProvider = Provider<DirectoryRepository>(
  (ref) => DirectoryRepository(ref.watch(dioProvider)),
);
