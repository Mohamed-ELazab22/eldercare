import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart' show FormData;
import 'package:eldercare/core/text/bidi.dart';
import 'package:eldercare/features/records/documents_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../../support/app_harness.dart';
import '../../support/fake_backend.dart';
import '../../support/records_fixtures.dart';

const _base = '/patients/u1';
final _pdf = Uint8List.fromList([37, 80, 68, 70, 45, 49]); // "%PDF-1"

class DocumentsBackend {
  DocumentsBackend({List<Map<String, dynamic>>? documents}) {
    docs =
        documents ??
        [
          documentJson(),
          documentJson(
            id: 'doc-2',
            title: 'X-ray',
            mimeType: 'image/png',
            sizeBytes: 1536000,
            recorder: recorderJson(
              id: 'doc1',
              role: 'doctor',
              name: 'Dr. Omar',
            ),
          ),
        ];
    backend
      ..on('GET', '/profiles/me', (_) => FakeResponse.error(404, 'x'))
      ..on('GET', '$_base/documents', (_) => FakeResponse(200, items(docs)))
      ..on('GET', '/documents/doc-1/download', (_) => FakeResponse(200, _pdf))
      ..on('POST', '$_base/documents', (r) {
        final form = r.data as FormData;
        final created = documentJson(
          id: 'doc-9',
          title: form.fields.single.value,
        );
        docs.insert(0, created);
        return FakeResponse(201, created);
      })
      ..on('DELETE', '/documents/doc-1', (_) {
        docs.removeWhere((d) => d['id'] == 'doc-1');
        return const FakeResponse(204);
      });
  }

  final backend = FakeBackend();
  final files = FakeDocumentFiles();
  late final List<Map<String, dynamic>> docs;

  Iterable<String> get methods => backend.requests.map((r) => r.method);
}

Future<void> openDocuments(
  WidgetTester tester,
  DocumentsBackend documents, {
  double textScale = 1.0,
  String language = 'en',
}) async {
  await pumpApp(
    tester,
    backend: documents.backend,
    storage: MemoryTokenStorage(session('a', 'r')),
    documentFiles: documents.files,
    textScale: textScale,
  );
  if (language != 'en') await setLanguage(tester, language);
  await scrollTo(tester, find.byKey(const Key('open-my-records')));
  await tester.tap(find.byKey(const Key('open-my-records')));
  await tester.pumpAndSettle();
  await scrollTo(tester, find.byKey(const Key('section-documents')));
  await tester.tap(find.byKey(const Key('section-documents')));
  await tester.pumpAndSettle();
}

/// Taps [finder] and waits until the screen is still.
Future<void> tapAndWait(
  WidgetTester tester,
  Finder finder,
  bool Function() done,
) async {
  await tester.tap(finder);
  await tester.pumpAndSettle();
  expect(done(), isTrue);
}

Future<void> tapUpload(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('add-record')));
  await tester.pumpAndSettle();
}

void main() {
  test('sizes are shown in B, KB or MB', () {
    expect(formatBytes(643), '643 B');
    expect(formatBytes(12 * 1024), '12 KB');
    expect(formatBytes(1536000), '1.5 MB');
  });

  test('left-to-right pieces are isolated so Arabic text keeps them whole', () {
    // LRI ... PDI keeps "643 B" in one block; FSI ... PDI lets a file name
    // choose its own direction.
    expect(ltrPart('643 B'), '\u2066643 B\u2069');
    expect(isolatedPart('تحليل.pdf'), '\u2068تحليل.pdf\u2069');
  });

  testWidgets('the list shows each document with its type, size, date and '
      'who uploaded it; only own uploads can be deleted', (tester) async {
    await openDocuments(tester, DocumentsBackend());

    expect(find.text('Blood test'), findsOneWidget);
    expect(
      find.text('${ltrPart('PDF')} · ${ltrPart('643 B')} · Dec 5, 2026'),
      findsOneWidget,
    );
    expect(find.text('X-ray'), findsOneWidget);
    expect(
      find.text('${ltrPart('PNG')} · ${ltrPart('1.5 MB')} · Dec 5, 2026'),
      findsOneWidget,
    );
    expect(find.text('Added by you'), findsOneWidget);
    expect(
      find.text('Added by ${isolatedPart('Dr. Omar')} (doctor)'),
      findsOneWidget,
    );
    expect(find.byKey(const Key('delete-doc-1')), findsOneWidget);
    expect(find.byKey(const Key('delete-doc-2')), findsNothing);
    expect(
      find.text('PDF, JPEG or PNG, up to 10 MB each; at most 50 documents.'),
      findsOneWidget,
    );
    await expectAccessibleTapTargets(tester);
  });

  testWidgets('opening downloads into the private folder and hands the file '
      'to the viewer', (tester) async {
    final documents = DocumentsBackend();
    await openDocuments(tester, documents);

    await tapAndWait(
      tester,
      find.byKey(const Key('open-doc-1')),
      () => documents.files.opened.isNotEmpty,
    );

    final opened = documents.files.opened.single;
    expect(opened.mimeType, 'application/pdf');
    final folder = await documents.files.folder();
    expect(opened.path, startsWith(folder.path));
    expect(opened.path, endsWith('doc-1.pdf'));
    expect(File(opened.path).readAsBytesSync(), _pdf);
  });

  testWidgets('no viewer app, or a refused download, is explained', (
    tester,
  ) async {
    final documents = DocumentsBackend()
      ..files.viewerAvailable = false
      ..backend.on(
        'GET',
        '/documents/doc-2/download',
        (_) => FakeResponse.error(403, 'forbidden'),
      );
    await openDocuments(tester, documents);

    await tapAndWait(
      tester,
      find.byKey(const Key('open-doc-1')),
      () => documents.files.opened.isNotEmpty,
    );
    expect(
      find.text('No app on this phone can open this file.'),
      findsOneWidget,
    );

    await tapAndWait(
      tester,
      find.byKey(const Key('open-doc-2')),
      () => find.text('Your account cannot do this.').evaluate().isNotEmpty,
    );
    expect(find.text('Your account cannot do this.'), findsOneWidget);
  });

  testWidgets('upload: pick, name it, send; the list shows it and the '
      "picker's copy is deleted", (tester) async {
    final documents = DocumentsBackend();
    documents.files.pickFile('lab results.pdf');
    await openDocuments(tester, documents);

    await tapUpload(tester);
    expect(
      find.text(
        'Selected file: ${isolatedPart('lab results.pdf')} (${ltrPart('5 B')})',
      ),
      findsOneWidget,
    );
    expect(find.text('lab results'), findsOneWidget); // suggested title
    await tester.enterText(
      find.byKey(const Key('document-title')),
      'Lab results Dec',
    );
    await tapAndWait(
      tester,
      find.byKey(const Key('send-document')),
      () => find.text('Document uploaded').evaluate().isNotEmpty,
    );

    final sent =
        documents.backend
                .calls('$_base/documents')
                .firstWhere((r) => r.method == 'POST')
                .data
            as FormData;
    expect(sent.fields.single.value, 'Lab results Dec');
    expect(sent.files.single.value.filename, 'lab results.pdf');
    expect(find.text('Document uploaded'), findsOneWidget);
    expect(find.text('Lab results Dec'), findsOneWidget);
    expect(documents.files.pickedCleared, 1);
  });

  testWidgets('a file over 10 MB is refused on the phone, before any '
      'upload', (tester) async {
    final documents = DocumentsBackend();
    documents.files.pickFile('scan.pdf', sizeBytes: 10 * 1024 * 1024 + 1);
    await openDocuments(tester, documents);

    await tapUpload(tester);

    expect(
      find.text('The file is larger than 10 MB. Choose a smaller file.'),
      findsOneWidget,
    );
    expect(find.byKey(const Key('send-document')), findsNothing);
    expect(documents.methods, isNot(contains('POST')));
    expect(documents.files.pickedCleared, 1);
  });

  testWidgets('exactly 10 MB is allowed', (tester) async {
    final documents = DocumentsBackend();
    documents.files.pickFile('scan.pdf', sizeBytes: 10 * 1024 * 1024);
    await openDocuments(tester, documents);

    await tapUpload(tester);

    expect(find.byKey(const Key('send-document')), findsOneWidget);
  });

  testWidgets('other file types and empty files are refused on the phone', (
    tester,
  ) async {
    final documents = DocumentsBackend();
    documents.files.pickFile('notes.docx');
    await openDocuments(tester, documents);

    await tapUpload(tester);
    expect(
      find.text('Only PDF, JPEG and PNG files can be uploaded.'),
      findsOneWidget,
    );

    documents.files.pickFile('empty.png', bytes: []);
    await tapUpload(tester);
    expect(find.text('The file is empty.'), findsOneWidget);
    expect(documents.methods, isNot(contains('POST')));
  });

  testWidgets('cancelling the picker does nothing', (tester) async {
    final documents = DocumentsBackend();
    await openDocuments(tester, documents);

    await tapUpload(tester);

    expect(find.byKey(const Key('send-document')), findsNothing);
    expect(find.text('Blood test'), findsOneWidget);
  });

  testWidgets('a server refusal stays on the upload screen with the reason', (
    tester,
  ) async {
    final documents = DocumentsBackend()
      ..backend.on(
        'POST',
        '$_base/documents',
        (_) => FakeResponse.error(409, 'document_limit_reached'),
      );
    documents.files.pickFile('scan.jpg');
    await openDocuments(tester, documents);

    await tapUpload(tester);
    await tapAndWait(
      tester,
      find.byKey(const Key('send-document')),
      () => find
          .text('This record already has 50 documents. Delete one first.')
          .evaluate()
          .isNotEmpty,
    );

    expect(
      find.text('This record already has 50 documents. Delete one first.'),
      findsOneWidget,
    );
    expect(find.byKey(const Key('send-document')), findsOneWidget);
  });

  testWidgets('the title is required and limited to 120 characters', (
    tester,
  ) async {
    final documents = DocumentsBackend();
    documents.files.pickFile('a.pdf');
    await openDocuments(tester, documents);
    await tapUpload(tester);

    await tester.enterText(find.byKey(const Key('document-title')), ' ');
    await tester.tap(find.byKey(const Key('send-document')));
    await tester.pumpAndSettle();
    expect(find.text('This field is required'), findsOneWidget);

    await tester.enterText(find.byKey(const Key('document-title')), 'x' * 121);
    await tester.tap(find.byKey(const Key('send-document')));
    await tester.pumpAndSettle();
    expect(find.text('Use at most 120 characters.'), findsOneWidget);
    expect(documents.methods, isNot(contains('POST')));
  });

  testWidgets('deleting an own upload asks first, then removes it', (
    tester,
  ) async {
    final documents = DocumentsBackend();
    await openDocuments(tester, documents);

    await tester.tap(find.byKey(const Key('delete-doc-1')));
    await tester.pumpAndSettle();
    expect(
      find.text('Delete "Blood test"? The file is removed permanently.'),
      findsOneWidget,
    );
    await tester.tap(find.byKey(const Key('confirm-delete')));
    await tester.pumpAndSettle();

    expect(documents.backend.calls('/documents/doc-1').single.method, 'DELETE');
    expect(find.text('Blood test'), findsNothing);
    expect(find.text('Document deleted'), findsOneWidget);
  });

  for (final language in ['en', 'ar']) {
    testWidgets('large text (1.5x) has no overflow, $language', (tester) async {
      final documents = DocumentsBackend();
      documents.files.pickFile('a-long-file-name-for-the-report.pdf');
      await openDocuments(
        tester,
        documents,
        textScale: 1.5,
        language: language,
      );
      expect(tester.takeException(), isNull);
      await tapUpload(tester);
      expect(tester.takeException(), isNull);
    });
  }
}
