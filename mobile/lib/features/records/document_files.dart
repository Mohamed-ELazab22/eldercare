import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart' show MultipartFile;
import 'package:file_picker/file_picker.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:open_filex/open_filex.dart';
import 'package:path_provider/path_provider.dart';

import 'records_models.dart';

/// A file the user picked for upload.
class PickedDocument {
  const PickedDocument({
    required this.path,
    required this.name,
    required this.sizeBytes,
  });

  final String path;
  final String name;
  final int sizeBytes;

  /// "pdf", "jpg" … in lower case; empty if the name has none.
  String get extension {
    final dot = name.lastIndexOf('.');
    return dot < 0 ? '' : name.substring(dot + 1).toLowerCase();
  }
}

/// Medical document files on the phone: picking a file to upload, and
/// keeping and showing downloaded copies.
///
/// A document is downloaded into the app's private temporary folder (no other
/// app can read it, and the app needs no storage permission), then handed to
/// the phone's viewer app. The system picker also copies the picked file into
/// the app's cache. All these copies are deleted after each upload, and on
/// logout, account deactivation, session expiry and every app start.
/// Known limitation: a viewer app may keep its own copy; the app cannot
/// control that.
class DocumentFiles {
  /// The folder for downloaded documents, created if needed.
  Future<Directory> folder() async {
    final temp = await getTemporaryDirectory();
    return Directory('${temp.path}${Platform.pathSeparator}documents')
        .create(recursive: true);
  }

  /// Deletes every downloaded document and every picked copy. Never throws:
  /// a failure here must not stop a logout.
  Future<void> clearAll() async {
    try {
      final dir = await folder();
      if (await dir.exists()) await dir.delete(recursive: true);
    } on Object {
      // Nothing more the app can do; the system may also clear the folder.
    }
    await clearPicked();
  }

  /// Saves a downloaded document in the private folder; returns its path.
  Future<String> save(MedicalDocument document, Uint8List bytes) =>
      saveAs(document.id, document.extension, bytes);

  /// Saves downloaded bytes as `<id>.<extension>` in the private folder (M6:
  /// a document shared through a referral); returns its path.
  Future<String> saveAs(String id, String extension, Uint8List bytes) async {
    final dir = await folder();
    final file = File('${dir.path}${Platform.pathSeparator}$id.$extension');
    await file.writeAsBytes(bytes, flush: true);
    return file.path;
  }

  /// The picked file as an upload part. Read from disk while sending, so a
  /// 10 MB file is never held in memory; can be read again for a retry.
  Future<MultipartFile> multipartFor(PickedDocument file) =>
      MultipartFile.fromFile(file.path, filename: file.name);

  /// Opens [path] in the phone's viewer. Returns false if no app can show it.
  Future<bool> open(String path, String mimeType) async {
    final result = await OpenFilex.open(path, type: mimeType);
    return result.type == ResultType.done;
  }

  /// Opens the system file picker (PDF, JPEG, PNG). null if cancelled.
  Future<PickedDocument?> pick() async {
    final file = await FilePicker.pickFile(
      type: FileType.custom,
      allowedExtensions: allowedDocumentExtensions,
    );
    final path = file?.path;
    if (file == null || path == null) return null;
    final size = file.lengthSync() ?? await file.length() ?? 0;
    return PickedDocument(path: path, name: file.name, sizeBytes: size);
  }

  /// Deletes the picker's copies of picked files. Never throws.
  Future<void> clearPicked() async {
    try {
      await FilePicker.clearTemporaryFiles();
    } on Object {
      // Not available on this platform, or nothing to delete.
    }
  }
}

final documentFilesProvider = Provider<DocumentFiles>((ref) => DocumentFiles());
