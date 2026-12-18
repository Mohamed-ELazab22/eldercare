import 'package:flutter_riverpod/flutter_riverpod.dart';

/// The current time. Screens read the time through this provider so that
/// tests can fix it (answer windows, "today", the reminder preview).
final clockProvider = Provider<DateTime Function()>((ref) => DateTime.now);
