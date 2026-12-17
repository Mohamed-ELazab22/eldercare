import 'dart:io';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:open_filex/open_filex.dart';
import 'package:path_provider/path_provider.dart';

/// Where opened medical documents are kept on the phone, and how they are
/// shown.
///
/// A document is downloaded into the app's private temporary folder (no other
/// app can read it, and the app needs no storage permission), then handed to
/// the phone's viewer app. All copies are deleted on logout, account
/// deactivation, session expiry and every app start. Known limitation: a
/// viewer app may keep its own copy; the app cannot control that.
class DocumentFiles {
  /// The folder for downloaded documents, created if needed.
  Future<Directory> folder() async {
    final temp = await getTemporaryDirectory();
    return Directory('${temp.path}${Platform.pathSeparator}documents')
        .create(recursive: true);
  }

  /// Deletes every downloaded document. Never throws: a failure here must not
  /// stop a logout.
  Future<void> clearAll() async {
    try {
      final dir = await folder();
      if (await dir.exists()) await dir.delete(recursive: true);
    } on Object {
      // Nothing more the app can do; the system may also clear the folder.
    }
  }

  /// Opens [path] in the phone's viewer. Returns false if no app can show it.
  Future<bool> open(String path, String mimeType) async {
    final result = await OpenFilex.open(path, type: mimeType);
    return result.type == ResultType.done;
  }
}

final documentFilesProvider = Provider<DocumentFiles>((ref) => DocumentFiles());
