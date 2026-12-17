import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/theme/app_colors.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../care/care_widgets.dart' show confirmAction;
import 'document_files.dart';
import 'record_widgets.dart';
import 'records_models.dart';
import 'records_repository.dart';

/// "643 B", "12 KB", "1.2 MB".
String formatBytes(int bytes) {
  if (bytes < 1024) return '$bytes B';
  if (bytes < 1024 * 1024) return '${(bytes / 1024).round()} KB';
  return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
}

/// Keeps a left-to-right piece such as "643 B" or "PDF" in one block inside
/// Arabic text. Without it the number, unit and dots get reordered on screen.
/// Uses the Unicode marks LRI (U+2066) ... PDI (U+2069).
String ltrPart(String value) => '\u2066$value\u2069';

/// Like [ltrPart] but the piece picks its own direction from its first
/// letter, for a file name that may be Arabic or English. FSI (U+2068).
String isolatedPart(String value) => '\u2068$value\u2069';

/// Why a picked file cannot be uploaded, checked on the phone before sending
/// (FR-024). The server refuses an oversized file at once, and the phone
/// would only see a broken connection instead of the server's answer.
/// null: the file may be sent. The server also checks the real file type.
String? pickedFileProblem(AppLocalizations l10n, PickedDocument file) {
  if (!allowedDocumentExtensions.contains(file.extension)) {
    return l10n.errorUnsupportedFileType;
  }
  if (file.sizeBytes > maxDocumentBytes) return l10n.errorFileTooLarge;
  if (file.sizeBytes == 0) return l10n.errorFileEmpty;
  return null;
}

class DocumentsScreen extends ConsumerStatefulWidget {
  const DocumentsScreen({
    super.key,
    required this.patientId,
    required this.viewer,
  });

  final String patientId;
  final RecordsViewer viewer;

  @override
  ConsumerState<DocumentsScreen> createState() => _DocumentsScreenState();
}

class _DocumentsScreenState extends ConsumerState<DocumentsScreen> {
  /// The document being downloaded, to show a spinner on its card.
  String? _opening;

  /// Shows [message] at once, replacing any message still on screen.
  void _say(String message) => ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(content: Text(message)));

  Future<void> _upload() async {
    final l10n = AppLocalizations.of(context);
    final files = ref.read(documentFilesProvider);
    final picked = await files.pick();
    if (picked == null || !mounted) return;
    try {
      final problem = pickedFileProblem(l10n, picked);
      if (problem != null) {
        _say(problem);
        return;
      }
      final uploaded = await Navigator.of(context).push<bool>(
        MaterialPageRoute(
          builder: (_) =>
              UploadDocumentScreen(patientId: widget.patientId, file: picked),
        ),
      );
      if (uploaded == true) {
        ref.invalidate(documentsProvider(widget.patientId));
      }
    } finally {
      // The picker's copy of the file is not needed any more.
      await files.clearPicked();
    }
  }

  Future<void> _open(MedicalDocument document) async {
    final l10n = AppLocalizations.of(context);
    final files = ref.read(documentFilesProvider);
    setState(() => _opening = document.id);
    try {
      final bytes = await ref
          .read(recordsRepositoryProvider)
          .downloadDocument(document.id);
      final path = await files.save(document, bytes);
      final shown = await files.open(path, document.mimeType);
      if (!shown) _say(l10n.errorNoViewer);
    } catch (e) {
      _say(errorMessage(l10n, e));
    } finally {
      if (mounted) setState(() => _opening = null);
    }
  }

  Future<void> _delete(MedicalDocument document) async {
    final l10n = AppLocalizations.of(context);
    final confirmed = await confirmAction(
      context,
      message: l10n.deleteDocumentConfirm(document.title),
      confirmLabel: l10n.delete,
      confirmKey: 'confirm-delete',
    );
    if (!confirmed) return;
    try {
      await ref.read(recordsRepositoryProvider).deleteDocument(document.id);
      ref.invalidate(documentsProvider(widget.patientId));
      _say(l10n.documentDeleted);
    } catch (e) {
      _say(errorMessage(l10n, e));
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final provider = documentsProvider(widget.patientId);
    return Scaffold(
      appBar: AppBar(title: Text(l10n.sectionDocuments)),
      floatingActionButton: widget.viewer.canUploadDocument
          ? AddRecordButton(label: l10n.uploadDocument, onPressed: _upload)
          : null,
      body: SafeArea(
        child: RecordList<MedicalDocument>(
          value: ref.watch(provider),
          onReload: () => ref.refresh(provider.future),
          emptyIcon: Icons.folder_open_outlined,
          emptyMessage: l10n.documentsEmpty,
          header: widget.viewer.canUploadDocument
              ? Padding(
                  padding: const EdgeInsets.only(bottom: 12),
                  child: Row(
                    children: [
                      const Icon(Icons.info_outline, size: 20),
                      const SizedBox(width: 8),
                      Expanded(child: Text(l10n.documentsHint)),
                    ],
                  ),
                )
              : null,
          itemBuilder: (context, d) => _DocumentCard(
            document: d,
            viewer: widget.viewer,
            opening: _opening == d.id,
            onOpen: _opening == null ? () => _open(d) : null,
            onDelete: widget.viewer.canDeleteDocument(d)
                ? () => _delete(d)
                : null,
          ),
        ),
      ),
    );
  }
}

class _DocumentCard extends StatelessWidget {
  const _DocumentCard({
    required this.document,
    required this.viewer,
    required this.opening,
    required this.onOpen,
    required this.onDelete,
  });

  final MedicalDocument document;
  final RecordsViewer viewer;
  final bool opening;
  final VoidCallback? onOpen;
  final VoidCallback? onDelete;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final text = Theme.of(context).textTheme;
    final kind = switch (document.mimeType) {
      'application/pdf' => 'PDF',
      'image/png' => 'PNG',
      _ => 'JPEG',
    };
    return Card(
      key: Key('record-${document.id}'),
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 8, 8),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(
                  document.isImage
                      ? Icons.image_outlined
                      : Icons.picture_as_pdf_outlined,
                  color: AppColors.forestGreen,
                  size: 32,
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(document.title, style: text.titleMedium),
                      const SizedBox(height: 4),
                      Text(
                        '${ltrPart(kind)} · '
                        '${ltrPart(formatBytes(document.sizeBytes))} · '
                        '${formatDate(context, document.createdAt)}',
                        style: text.bodyMedium,
                      ),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            RecorderLabel(entry: document, viewer: viewer),
            const SizedBox(height: 4),
            Wrap(
              spacing: 8,
              children: [
                SizedBox(
                  height: 48,
                  child: TextButton.icon(
                    key: Key('open-${document.id}'),
                    onPressed: onOpen,
                    icon: opening
                        ? const SizedBox.square(
                            dimension: 20,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.open_in_new),
                    label: Text(
                      opening ? l10n.openingDocument : l10n.openDocument,
                    ),
                  ),
                ),
                if (onDelete != null)
                  SizedBox(
                    height: 48,
                    child: TextButton.icon(
                      key: Key('delete-${document.id}'),
                      style: TextButton.styleFrom(
                        foregroundColor: AppColors.statusError,
                      ),
                      onPressed: onDelete,
                      icon: const Icon(Icons.delete_outline),
                      label: Text(l10n.delete),
                    ),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

/// Names the picked file and sends it, showing the progress.
class UploadDocumentScreen extends ConsumerStatefulWidget {
  const UploadDocumentScreen({
    super.key,
    required this.patientId,
    required this.file,
  });

  final String patientId;
  final PickedDocument file;

  @override
  ConsumerState<UploadDocumentScreen> createState() =>
      _UploadDocumentScreenState();
}

class _UploadDocumentScreenState extends ConsumerState<UploadDocumentScreen> {
  final _form = GlobalKey<FormState>();
  late final _title = TextEditingController(text: _suggestedTitle());

  /// null while not sending; 0..1 while sending.
  double? _progress;
  String? _error;

  /// The file name without its extension, as a starting title.
  String _suggestedTitle() {
    final name = widget.file.name;
    final dot = name.lastIndexOf('.');
    final base = (dot > 0 ? name.substring(0, dot) : name).trim();
    return base.length > 120 ? base.substring(0, 120) : base;
  }

  @override
  void dispose() {
    _title.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    if (!_form.currentState!.validate()) return;
    final l10n = AppLocalizations.of(context);
    setState(() {
      _progress = 0;
      _error = null;
    });
    try {
      await ref
          .read(recordsRepositoryProvider)
          .uploadDocument(
            widget.patientId,
            title: _title.text.trim(),
            file: await ref
                .read(documentFilesProvider)
                .multipartFor(widget.file),
            onProgress: (p) {
              if (mounted) setState(() => _progress = p);
            },
          );
      if (!mounted) return;
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(l10n.documentUploaded)));
      Navigator.of(context).pop(true);
    } catch (e) {
      if (mounted) setState(() => _error = errorMessage(l10n, e));
    } finally {
      if (mounted) setState(() => _progress = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final sending = _progress != null;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.uploadDocument)),
      body: SafeArea(
        child: Form(
          key: _form,
          child: ListView(
            padding: const EdgeInsets.all(24),
            children: [
              Row(
                children: [
                  const Icon(Icons.attach_file),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      l10n.selectedFile(
                        isolatedPart(widget.file.name),
                        ltrPart(formatBytes(widget.file.sizeBytes)),
                      ),
                      style: Theme.of(context).textTheme.bodyLarge,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 24),
              TextFormField(
                key: const Key('document-title'),
                controller: _title,
                enabled: !sending,
                decoration: InputDecoration(labelText: l10n.fieldDocumentTitle),
                validator: (v) => requiredText(l10n, v, 120),
              ),
              const SizedBox(height: 24),
              if (sending) ...[
                Semantics(
                  liveRegion: true,
                  child: Text(
                    l10n.uploadProgress((_progress! * 100).round()),
                    key: const Key('upload-progress'),
                  ),
                ),
                const SizedBox(height: 8),
                LinearProgressIndicator(value: _progress, minHeight: 8),
                const SizedBox(height: 16),
              ],
              if (_error != null) ...[
                ErrorMessage(_error!),
                const SizedBox(height: 16),
              ],
              SubmitButton(
                key: const Key('send-document'),
                label: l10n.uploadButton,
                busy: sending,
                onPressed: _send,
                height: 56,
              ),
            ],
          ),
        ),
      ),
    );
  }
}
