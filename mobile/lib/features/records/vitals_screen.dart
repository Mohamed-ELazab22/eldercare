import 'dart:math' as math;

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/api/error_messages.dart';
import '../../core/theme/app_colors.dart';
import '../../core/widgets/common.dart';
import '../../l10n/app_localizations.dart';
import '../care/care_widgets.dart' show confirmAction, formatDateTime;
import 'record_widgets.dart';
import 'records_models.dart';
import 'records_repository.dart';

// --- labels -------------------------------------------------------------------

String vitalLabel(AppLocalizations l10n, VitalType type) => switch (type) {
  VitalType.bloodPressure => l10n.vitalBloodPressure,
  VitalType.heartRate => l10n.vitalHeartRate,
  VitalType.temperature => l10n.vitalTemperature,
  VitalType.oxygenSaturation => l10n.vitalOxygen,
  VitalType.weight => l10n.vitalWeight,
};

String vitalUnit(AppLocalizations l10n, VitalType type) => switch (type) {
  VitalType.bloodPressure => l10n.unitMmHg,
  VitalType.heartRate => l10n.unitBpm,
  VitalType.temperature => l10n.unitCelsius,
  VitalType.oxygenSaturation => l10n.unitPercent,
  VitalType.weight => l10n.unitKg,
};

/// "130/85" or "37.2". Only the number; the app never says whether a value
/// is normal or not.
String vitalValueText(VitalSign v) => v.type == VitalType.bloodPressure
    ? '${v.systolic}/${v.diastolic}'
    : '${v.single}';

/// Periods the chart offers (days).
const vitalPeriods = [7, 30, 90];

String periodLabel(AppLocalizations l10n, int days) => switch (days) {
  7 => l10n.period7,
  30 => l10n.period30,
  _ => l10n.period90,
};

// --- list and chart (FR-022, FR-023) -----------------------------------------

class VitalsScreen extends ConsumerStatefulWidget {
  const VitalsScreen({
    super.key,
    required this.patientId,
    required this.viewer,
  });

  final String patientId;
  final RecordsViewer viewer;

  @override
  ConsumerState<VitalsScreen> createState() => _VitalsScreenState();
}

class _VitalsScreenState extends ConsumerState<VitalsScreen> {
  VitalType _type = VitalType.bloodPressure;
  int _days = 30;

  VitalsQuery get _query =>
      (patientId: widget.patientId, type: _type, days: _days);

  Future<void> _openForm([VitalSign? entry]) async {
    final saved = await Navigator.of(context).push<bool>(
      MaterialPageRoute(
        builder: (_) => VitalForm(
          patientId: widget.patientId,
          initialType: _type,
          entry: entry,
        ),
      ),
    );
    // Every period and type may have changed.
    if (saved == true) ref.invalidate(vitalsProvider);
  }

  Future<void> _delete(VitalSign vital) async {
    final l10n = AppLocalizations.of(context);
    final messenger = ScaffoldMessenger.of(context);
    final confirmed = await confirmAction(
      context,
      message: l10n.deleteReadingConfirm,
      confirmLabel: l10n.delete,
      confirmKey: 'confirm-delete',
    );
    if (!confirmed) return;
    try {
      await ref
          .read(recordsRepositoryProvider)
          .deleteVital(widget.patientId, vital.id);
      ref.invalidate(vitalsProvider);
      messenger.showSnackBar(SnackBar(content: Text(l10n.readingDeleted)));
    } catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(errorMessage(l10n, e))));
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final provider = vitalsProvider(_query);
    final value = ref.watch(provider);
    return Scaffold(
      appBar: AppBar(title: Text(l10n.sectionVitals)),
      floatingActionButton: widget.viewer.canAddVital
          ? AddRecordButton(label: l10n.addReading, onPressed: _openForm)
          : null,
      body: SafeArea(
        child: RefreshIndicator(
          onRefresh: () => ref.refresh(provider.future),
          child: ListView(
            padding: const EdgeInsets.fromLTRB(16, 16, 16, 96),
            children: [
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final t in VitalType.values)
                    ChoiceChip(
                      key: Key('vital-type-${t.apiName}'),
                      label: Text(vitalLabel(l10n, t)),
                      selected: t == _type,
                      onSelected: (_) => setState(() => _type = t),
                    ),
                ],
              ),
              const SizedBox(height: 16),
              SegmentedButton<int>(
                showSelectedIcon: false,
                segments: [
                  for (final d in vitalPeriods)
                    ButtonSegment(
                      value: d,
                      label: Text(periodLabel(l10n, d), key: Key('period-$d')),
                    ),
                ],
                selected: {_days},
                onSelectionChanged: (s) => setState(() => _days = s.single),
              ),
              const SizedBox(height: 16),
              ...value.when(
                loading: () => [
                  const Padding(
                    padding: EdgeInsets.all(32),
                    child: LoadingView(),
                  ),
                ],
                error: (e, _) => [
                  ErrorView(
                    message: errorMessage(l10n, e),
                    onRetry: () => ref.invalidate(provider),
                  ),
                ],
                data: (page) => _readings(context, page),
              ),
            ],
          ),
        ),
      ),
    );
  }

  List<Widget> _readings(BuildContext context, VitalPage page) {
    final l10n = AppLocalizations.of(context);
    if (page.items.isEmpty) {
      return [
        EmptyState(
          icon: Icons.monitor_heart_outlined,
          message: l10n.vitalsEmpty,
        ),
      ];
    }
    return [
      Card(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(8, 16, 16, 8),
          child: VitalChart(items: page.items, type: _type, days: _days),
        ),
      ),
      const SizedBox(height: 24),
      Text(l10n.readingsTitle, style: Theme.of(context).textTheme.titleLarge),
      if (page.total > page.items.length)
        Text(l10n.moreReadings(page.items.length, page.total)),
      const SizedBox(height: 8),
      for (final v in page.items)
        RecordCard(
          entry: v,
          viewer: widget.viewer,
          title: '${vitalValueText(v)} ${vitalUnit(l10n, v.type)}',
          subtitle: formatDateTime(context, v.measuredAt),
          onEdit: widget.viewer.canEdit(v) ? () => _openForm(v) : null,
          trailing: widget.viewer.canDeleteVital(v)
              ? IconButton(
                  key: Key('delete-${v.id}'),
                  tooltip: l10n.deleteReading,
                  onPressed: () => _delete(v),
                  icon: const Icon(
                    Icons.delete_outline,
                    color: AppColors.statusError,
                  ),
                )
              : null,
        ),
    ];
  }
}

/// A line chart of one vital-sign type over the chosen period. Blood pressure
/// has two lines: systolic (solid, round dots) and diastolic (dashed, square
/// dots), told apart by line style and a legend, not by colour alone.
///
/// Screen readers get a one-sentence summary; every value is also in the list
/// below the chart.
class VitalChart extends StatelessWidget {
  const VitalChart({
    super.key,
    required this.items,
    required this.type,
    required this.days,
  });

  /// Latest first, as the server returns them.
  final List<VitalSign> items;
  final VitalType type;
  final int days;

  static const _hour = 3600 * 1000;

  double _x(DateTime t) => t.millisecondsSinceEpoch / _hour;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final locale = Localizations.localeOf(context).toLanguageTag();
    final points = items.reversed.toList(); // oldest first
    final isBp = type == VitalType.bloodPressure;

    List<FlSpot> spots(num? Function(VitalSign) pick) => [
      for (final v in points)
        if (pick(v) != null) FlSpot(_x(v.measuredAt), pick(v)!.toDouble()),
    ];

    final lines = isBp
        ? [spots((v) => v.systolic), spots((v) => v.diastolic)]
        : [spots((v) => v.single)];
    final ys = [for (final l in lines) ...l.map((s) => s.y)];
    final low = ys.reduce(math.min);
    final high = ys.reduce(math.max);
    final pad = math.max((high - low) * 0.15, type.decimals ? 0.5 : 5);

    final now = DateTime.now();
    final maxX = _x(now);
    final minX = _x(now.subtract(Duration(days: days)));

    LineChartBarData line(List<FlSpot> data, {required bool second}) =>
        LineChartBarData(
          spots: data,
          color: second ? AppColors.statusWarning : AppColors.forestGreen,
          barWidth: 3,
          dashArray: second ? [8, 5] : null,
          dotData: FlDotData(
            getDotPainter: (_, _, _, _) => second
                ? FlDotSquarePainter(
                    size: 8,
                    color: AppColors.statusWarning,
                    strokeColor: AppColors.statusWarning,
                  )
                : FlDotCirclePainter(radius: 4, color: AppColors.forestGreen),
          ),
        );

    Widget axisText(String text) =>
        Text(text, style: const TextStyle(fontSize: 12));

    final chart = SizedBox(
      height: 220,
      // Time runs left to right in both languages.
      child: Directionality(
        textDirection: TextDirection.ltr,
        child: LineChart(
          LineChartData(
            minX: minX,
            maxX: maxX,
            minY: (low - pad).floorToDouble(),
            maxY: (high + pad).ceilToDouble(),
            lineTouchData: const LineTouchData(enabled: false),
            borderData: FlBorderData(show: false),
            gridData: const FlGridData(drawVerticalLine: false),
            lineBarsData: [
              for (var i = 0; i < lines.length; i++)
                line(lines[i], second: i == 1),
            ],
            titlesData: FlTitlesData(
              topTitles: const AxisTitles(),
              rightTitles: const AxisTitles(),
              leftTitles: AxisTitles(
                sideTitles: SideTitles(
                  showTitles: true,
                  reservedSize: 44,
                  // Only round values, not the exact chart edges.
                  minIncluded: false,
                  maxIncluded: false,
                  getTitlesWidget: (value, meta) => SideTitleWidget(
                    meta: meta,
                    child: axisText(meta.formattedValue),
                  ),
                ),
              ),
              bottomTitles: AxisTitles(
                sideTitles: SideTitles(
                  showTitles: true,
                  reservedSize: 32,
                  minIncluded: false,
                  maxIncluded: false,
                  interval: (maxX - minX) / 3,
                  getTitlesWidget: (value, meta) => SideTitleWidget(
                    meta: meta,
                    child: axisText(
                      DateFormat.Md(locale).format(
                        DateTime.fromMillisecondsSinceEpoch(
                          (value * _hour).round(),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Semantics(
          key: const Key('vital-chart'),
          label: l10n.chartSummary(items.length, days),
          child: ExcludeSemantics(child: chart),
        ),
        if (isBp) ...[
          const SizedBox(height: 8),
          _LegendRow(
            sample: _LineSample(color: AppColors.forestGreen),
            label: l10n.systolicLabel,
          ),
          _LegendRow(
            sample: _LineSample(color: AppColors.statusWarning, dashed: true),
            label: l10n.diastolicLabel,
          ),
        ],
      ],
    );
  }
}

class _LegendRow extends StatelessWidget {
  const _LegendRow({required this.sample, required this.label});
  final Widget sample;
  final String label;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsetsDirectional.only(start: 8, top: 4),
    child: Row(
      children: [
        sample,
        const SizedBox(width: 8),
        Expanded(child: Text(label)),
      ],
    ),
  );
}

/// A short solid or dashed line, as drawn in the chart.
class _LineSample extends StatelessWidget {
  const _LineSample({required this.color, this.dashed = false});
  final Color color;
  final bool dashed;

  @override
  Widget build(BuildContext context) => SizedBox(
    width: 32,
    height: 12,
    child: Row(
      children: [
        for (var i = 0; i < (dashed ? 3 : 1); i++) ...[
          if (i > 0) const SizedBox(width: 4),
          Container(width: dashed ? 8 : 32, height: 3, color: color),
        ],
      ],
    ),
  );
}

// --- entry form ---------------------------------------------------------------

/// Reads a number typed on an Arabic or English keyboard ("٣٧٫٢", "37,2" and
/// "37.2" are the same). Returns null if it is not a number.
num? parseVitalNumber(String text) {
  const arabicDigits = '٠١٢٣٤٥٦٧٨٩';
  const persianDigits = '۰۱۲۳۴۵۶۷۸۹';
  final buffer = StringBuffer();
  for (final char in text.trim().split('')) {
    final a = arabicDigits.indexOf(char);
    final p = persianDigits.indexOf(char);
    if (a >= 0) {
      buffer.write(a);
    } else if (p >= 0) {
      buffer.write(p);
    } else if (char == '٫' || char == ',') {
      buffer.write('.');
    } else {
      buffer.write(char);
    }
  }
  final normalized = buffer.toString();
  if (!RegExp(r'^\d+(\.\d+)?$').hasMatch(normalized)) return null;
  return num.parse(normalized);
}

/// The same checks as the server (SRS 6.7), so most mistakes are caught
/// before sending. These are typing-mistake limits, not clinical limits.
String? validateVitalNumber(
  AppLocalizations l10n,
  String? text, {
  required num min,
  required num max,
  required bool decimals,
}) {
  final value = parseVitalNumber(text ?? '');
  if (value == null) return l10n.validationNumber;
  final hasDecimal = value != value.truncate();
  if (hasDecimal && !decimals) return l10n.validationWholeNumber;
  if (hasDecimal && ((value * 10) - (value * 10).round()).abs() > 1e-9) {
    return l10n.validationOneDecimal;
  }
  if (value < min || value > max) {
    return l10n.errorVitalOutOfRange('$min', '$max');
  }
  return null;
}

class VitalForm extends ConsumerStatefulWidget {
  const VitalForm({
    super.key,
    required this.patientId,
    required this.initialType,
    this.entry,
  });

  final String patientId;
  final VitalType initialType;

  /// null: add a new reading. An edit can change the value and the time, not
  /// the type.
  final VitalSign? entry;

  @override
  ConsumerState<VitalForm> createState() => _VitalFormState();
}

class _VitalFormState extends ConsumerState<VitalForm>
    with RecordFormState<VitalForm> {
  late VitalType _type = widget.entry?.type ?? widget.initialType;
  late final _value = TextEditingController(
    text: widget.entry?.single?.toString(),
  );
  late final _systolic = TextEditingController(
    text: widget.entry?.systolic?.toString(),
  );
  late final _diastolic = TextEditingController(
    text: widget.entry?.diastolic?.toString(),
  );
  late DateTime _measuredAt = widget.entry?.measuredAt ?? DateTime.now();
  bool _future = false;

  @override
  void dispose() {
    _value.dispose();
    _systolic.dispose();
    _diastolic.dispose();
    super.dispose();
  }

  bool get _isBp => _type == VitalType.bloodPressure;

  /// At most 5 minutes in the future, as on the server.
  @override
  bool validateExtra() {
    final limit = DateTime.now().add(const Duration(minutes: 5));
    setState(() => _future = _measuredAt.isAfter(limit));
    return !_future;
  }

  Map<String, num> _valueJson() => _isBp
      ? {
          'systolic': parseVitalNumber(_systolic.text)!,
          'diastolic': parseVitalNumber(_diastolic.text)!,
        }
      : {'value': parseVitalNumber(_value.text)!};

  void _save() => save(
    () => ref
        .read(recordsRepositoryProvider)
        .saveVital(
          widget.patientId,
          type: _type,
          value: _valueJson(),
          measuredAt: _measuredAt,
          entryId: widget.entry?.id,
        ),
  );

  Future<void> _pickDate() async {
    final now = DateTime.now();
    final picked = await showDatePicker(
      context: context,
      initialDate: _measuredAt,
      firstDate: DateTime(now.year - 5),
      lastDate: now,
      initialEntryMode: DatePickerEntryMode.input,
    );
    if (picked == null) return;
    setState(
      () => _measuredAt = DateTime(
        picked.year,
        picked.month,
        picked.day,
        _measuredAt.hour,
        _measuredAt.minute,
      ),
    );
  }

  Future<void> _pickTime() async {
    final picked = await showTimePicker(
      context: context,
      initialTime: TimeOfDay.fromDateTime(_measuredAt),
      initialEntryMode: TimePickerEntryMode.input,
    );
    if (picked == null) return;
    setState(
      () => _measuredAt = DateTime(
        _measuredAt.year,
        _measuredAt.month,
        _measuredAt.day,
        picked.hour,
        picked.minute,
      ),
    );
  }

  Widget _numberField(
    String key,
    TextEditingController controller,
    String label, {
    required num min,
    required num max,
    String? Function()? extraCheck,
  }) {
    final l10n = AppLocalizations.of(context);
    return TextFormField(
      key: Key(key),
      controller: controller,
      keyboardType: TextInputType.numberWithOptions(decimal: _type.decimals),
      style: const TextStyle(fontSize: 20),
      decoration: InputDecoration(
        labelText: label,
        suffixText: vitalUnit(l10n, _type),
      ),
      validator: (v) =>
          validateVitalNumber(
            l10n,
            v,
            min: min,
            max: max,
            decimals: _type.decimals,
          ) ??
          extraCheck?.call(),
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final adding = widget.entry == null;
    return Scaffold(
      appBar: AppBar(title: Text(adding ? l10n.addReading : l10n.edit)),
      body: SafeArea(
        child: Form(
          key: form,
          child: ListView(
            padding: const EdgeInsets.all(24),
            children: [
              if (adding) ...[
                Text(
                  l10n.fieldVitalType,
                  style: Theme.of(context).textTheme.titleMedium,
                ),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    for (final t in VitalType.values)
                      ChoiceChip(
                        key: Key('form-type-${t.apiName}'),
                        label: Text(vitalLabel(l10n, t)),
                        selected: t == _type,
                        onSelected: (_) => setState(() => _type = t),
                      ),
                  ],
                ),
                const SizedBox(height: 24),
              ] else ...[
                Text(
                  vitalLabel(l10n, _type),
                  style: Theme.of(context).textTheme.titleLarge,
                ),
                const SizedBox(height: 16),
              ],
              if (_isBp) ...[
                _numberField(
                  'systolic',
                  _systolic,
                  l10n.systolicLabel,
                  min: VitalType.bloodPressure.min,
                  max: VitalType.bloodPressure.max,
                ),
                const SizedBox(height: 16),
                _numberField(
                  'diastolic',
                  _diastolic,
                  l10n.diastolicLabel,
                  min: VitalType.diastolicMin,
                  max: VitalType.diastolicMax,
                  extraCheck: () {
                    final s = parseVitalNumber(_systolic.text);
                    final d = parseVitalNumber(_diastolic.text);
                    return s != null && d != null && s <= d
                        ? l10n.validationSystolicHigher
                        : null;
                  },
                ),
              ] else
                _numberField(
                  'vital-value',
                  _value,
                  vitalLabel(l10n, _type),
                  min: _type.min,
                  max: _type.max,
                ),
              const SizedBox(height: 24),
              Text(
                l10n.fieldMeasuredAt,
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  SizedBox(
                    height: 48,
                    child: OutlinedButton.icon(
                      key: const Key('measured-date'),
                      onPressed: _pickDate,
                      icon: const Icon(Icons.calendar_today_outlined),
                      label: Text(formatDate(context, _measuredAt)),
                    ),
                  ),
                  SizedBox(
                    height: 48,
                    child: OutlinedButton.icon(
                      key: const Key('measured-time'),
                      onPressed: _pickTime,
                      icon: const Icon(Icons.schedule),
                      label: Text(
                        TimeOfDay.fromDateTime(_measuredAt).format(context),
                      ),
                    ),
                  ),
                ],
              ),
              if (_future) ...[
                const SizedBox(height: 8),
                ErrorMessage(l10n.errorMeasuredInFuture),
              ],
              ...saveButton(l10n, _save),
            ],
          ),
        ),
      ),
    );
  }
}
