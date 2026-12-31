import 'package:eldercare/core/text/bidi.dart';
import 'package:eldercare/core/text/names.dart';
import 'package:eldercare/features/home/greeting.dart';
import 'package:eldercare/features/profile/profile_models.dart';
import 'package:eldercare/l10n/app_localizations_ar.dart';
import 'package:eldercare/l10n/app_localizations_en.dart';
import 'package:flutter_test/flutter_test.dart';

PatientProfile patient(String name, String? gender, {String zone = 'UTC'}) =>
    PatientProfile(
      userId: 'p1',
      email: 'p@example.test',
      fullName: name,
      dateOfBirth: null,
      gender: gender,
      preferredLanguage: 'en',
      timezone: zone,
      emergencyContact: null,
    );

void main() {
  final en = AppLocalizationsEn();
  final ar = AppLocalizationsAr();

  group('honorifics (M16, item 5)', () {
    test('patient: Mr. or Mrs. from the gender, Mr. when empty', () {
      expect(
        patientTitled(en, 'Mahmoud', 'male'),
        'Mr. ${isolatedPart('Mahmoud')}',
      );
      expect(
        patientTitled(en, 'Fatma', 'female'),
        'Mrs. ${isolatedPart('Fatma')}',
      );
      expect(patientTitled(en, 'Sam', null), 'Mr. ${isolatedPart('Sam')}');
    });

    test('patient in Arabic: أ/ for men and women', () {
      expect(patientTitled(ar, 'محمود', 'male'), 'أ/ ${isolatedPart('محمود')}');
      expect(
        patientTitled(ar, 'فاطمة', 'female'),
        'أ/ ${isolatedPart('فاطمة')}',
      );
      expect(patientTitled(ar, 'سامي', null), 'أ/ ${isolatedPart('سامي')}');
    });

    test('doctor and physiotherapist: Dr. and د/', () {
      expect(doctorTitled(en, 'Sara Ali'), 'Dr. ${isolatedPart('Sara Ali')}');
      expect(doctorTitled(ar, 'سارة علي'), 'د/ ${isolatedPart('سارة علي')}');
    });

    test('a Latin name in Arabic stays one isolated piece after the title', () {
      // Without the isolate, «د/» and a Latin name reorder on screen.
      expect(doctorTitled(ar, 'Ahmed Kamal'), 'د/ \u2068Ahmed Kamal\u2069');
      expect(patientTitled(ar, 'Sara', 'female'), 'أ/ \u2068Sara\u2069');
    });

    test('a name that already has a title gets no second one', () {
      for (final name in [
        'Dr. Mona Adel',
        'dr Mona',
        'د. منى',
        'د/ منى',
        'دكتور كريم',
        'Mrs. ${isolatedPart('Fatma')}',
      ]) {
        expect(doctorTitled(en, name), isolatedPart(name));
        expect(patientTitled(ar, name, 'female'), isolatedPart(name));
      }
    });
  });

  group('first name', () {
    test('the first word, and two words for compound names', () {
      expect(firstName('Mahmoud Abdallah'), 'Mahmoud');
      expect(firstName('  Sara   Ali '), 'Sara');
      expect(firstName('عبد الرحمن علي'), 'عبد الرحمن');
      expect(firstName('Abdel Rahman Ali'), 'Abdel Rahman');
      expect(firstName('أبو بكر سالم'), 'أبو بكر');
      expect(firstName('Mona'), 'Mona');
    });

    test('a typed title is left out (the right one is added)', () {
      expect(firstName('Dr. Mona Adel'), 'Mona');
      expect(firstName('د/ سارة علي'), 'سارة');
    });
  });

  group('greeting', () {
    test('part of the day: morning, afternoon, evening', () {
      expect(dayPart(DateTime(2026, 12, 31, 8)), 'morning');
      expect(dayPart(DateTime(2026, 12, 31, 11, 59)), 'morning');
      expect(dayPart(DateTime(2026, 12, 31, 12)), 'afternoon');
      expect(dayPart(DateTime(2026, 12, 31, 16, 59)), 'afternoon');
      expect(dayPart(DateTime(2026, 12, 31, 17)), 'evening');
    });

    test('English patient, first name and title', () {
      final at = DateTime.utc(2026, 12, 31, 8);
      expect(
        homeGreeting(en, patient('Mahmoud Abdallah', 'male'), at),
        'Good morning, Mr. ${isolatedPart('Mahmoud')}',
      );
      expect(
        homeGreeting(en, patient('Fatma Hassan', 'female'), at),
        'Good morning, Mrs. ${isolatedPart('Fatma')}',
      );
    });

    test('Arabic patient: صباح الخير before noon, مساء الخير after', () {
      expect(
        homeGreeting(
          ar,
          patient('محمود عبد الله', 'male'),
          DateTime.utc(2026, 12, 31, 8),
        ),
        'صباح الخير يا أ/ ${isolatedPart('محمود')}',
      );
      expect(
        homeGreeting(
          ar,
          patient('فاطمة حسن', 'female'),
          DateTime.utc(2026, 12, 31, 14),
        ),
        'مساء الخير يا أ/ ${isolatedPart('فاطمة')}',
      );
    });

    test("the patient's time zone decides, not the phone's", () {
      // 09:30 UTC is 11:30 in Cairo (morning) but 15:00 in Kolkata.
      final at = DateTime.utc(2026, 12, 31, 9, 30);
      expect(
        homeGreeting(en, patient('Sam', null, zone: 'Africa/Cairo'), at),
        'Good morning, Mr. ${isolatedPart('Sam')}',
      );
      expect(
        homeGreeting(en, patient('Sam', null, zone: 'Asia/Kolkata'), at),
        'Good afternoon, Mr. ${isolatedPart('Sam')}',
      );
    });
  });
}
