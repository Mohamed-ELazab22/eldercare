import 'dart:math';

/// The content of today's mind exercise (M13, ADR-039).
///
/// Everything here is our own: everyday Egyptian market items and simple sums
/// with pounds. Nothing comes from MMSE, MoCA, Digit Span or any other
/// published test. The games are chosen from the date, so opening them again
/// on the same day shows the same games.

/// One market item, in both languages.
typedef MarketItem = ({String ar, String en});

const marketItems = <MarketItem>[
  (ar: 'عيش', en: 'Bread'),
  (ar: 'طماطم', en: 'Tomatoes'),
  (ar: 'جبنة', en: 'Cheese'),
  (ar: 'شاي', en: 'Tea'),
  (ar: 'سكر', en: 'Sugar'),
  (ar: 'رز', en: 'Rice'),
  (ar: 'لبن', en: 'Milk'),
  (ar: 'بيض', en: 'Eggs'),
  (ar: 'بطاطس', en: 'Potatoes'),
  (ar: 'بصل', en: 'Onions'),
  (ar: 'عدس', en: 'Lentils'),
  (ar: 'فول', en: 'Fava beans'),
  (ar: 'موز', en: 'Bananas'),
  (ar: 'برتقان', en: 'Oranges'),
  (ar: 'زيت', en: 'Cooking oil'),
  (ar: 'مكرونة', en: 'Pasta'),
];

/// Game sizes (decision D2). The server checks the same numbers.
const shoppingListSize = 4;
const shoppingChoices = 8;
const pairsCount = 4;
const moneyQuestions = 3;

/// One sum: "You have [have] pounds and buy something for [price]."
class MoneyQuestion {
  const MoneyQuestion(this.have, this.price, this.options);
  final int have;
  final int price;

  /// Three choices, the right one among them.
  final List<int> options;
  int get answer => have - price;
}

/// One day of the calendar question: three choices each.
class CalendarQuestion {
  const CalendarQuestion(this.today, this.dayOptions, this.dateOptions);
  final DateTime today;
  final List<DateTime> dayOptions; // weekday choices
  final List<DateTime> dateOptions; // day-of-month choices
}

class MindDay {
  MindDay._(
    this.shoppingList,
    this.shoppingGrid,
    this.money,
    this.pairs,
    this.calendar,
  );

  /// The same games all day long: the random choices are seeded by the date.
  factory MindDay.forDate(DateTime today) {
    final day = DateTime(today.year, today.month, today.day);
    final random = Random(day.year * 10000 + day.month * 100 + day.day);
    final items = [...marketItems]..shuffle(random);
    final list = items.take(shoppingListSize).toList();
    final grid = items.take(shoppingChoices).toList()..shuffle(random);

    final money = <MoneyQuestion>[];
    const wallets = [20, 50, 100, 200];
    while (money.length < moneyQuestions) {
      final have = wallets[random.nextInt(wallets.length)];
      // A round price below what you have, in steps of 5 pounds.
      final price = 5 * (1 + random.nextInt(have ~/ 5 - 1));
      final answer = have - price;
      final step = have >= 100 ? 10 : 5;
      final wrong = <int>{
        for (final d in [-2, -1, 1, 2])
          if (answer + d * step > 0) answer + d * step,
      }.toList()..shuffle(random);
      final options = [answer, ...wrong.take(2)]..shuffle(random);
      money.add(MoneyQuestion(have, price, options));
    }

    // Pairs: 4 picture kinds, each twice, shuffled (the screen draws them).
    final kinds = List<int>.generate(pairCards.length, (i) => i)
      ..shuffle(random);
    final pairs = [
      for (final k in kinds.take(pairsCount)) ...[k, k],
    ]..shuffle(random);

    final dayOptions = [
      day,
      day.add(const Duration(days: 1)),
      day.subtract(const Duration(days: 1)),
    ]..shuffle(random);
    final dateOptions = [
      day,
      day.add(const Duration(days: 2)),
      day.subtract(const Duration(days: 2)),
    ]..shuffle(random);
    return MindDay._(
      list,
      grid,
      money,
      pairs,
      CalendarQuestion(day, dayOptions, dateOptions),
    );
  }

  /// The items to remember, and the 8 to pick them from later.
  final List<MarketItem> shoppingList;
  final List<MarketItem> shoppingGrid;
  final List<MoneyQuestion> money;

  /// Card faces by index into [pairCards]; each appears twice.
  final List<int> pairs;
  final CalendarQuestion calendar;
}

/// The pictures on the pair cards, drawn in calm colours (no red).
const pairCards = <String>['sun', 'flower', 'house', 'cup', 'tree', 'moon'];

/// How many of the patient's picks were on the list (never more than 4).
int shoppingCorrect(List<MarketItem> list, Set<MarketItem> picked) =>
    picked.where(list.contains).length;
