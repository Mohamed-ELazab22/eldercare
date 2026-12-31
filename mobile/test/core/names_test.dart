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
      expect(patientTitled(en, 'Mahmoud', 'male'), 'Mr. Mahmoud');
      expect(patientTitled(en, 'Fatma', 'female'), 'Mrs. Fatma');
      expect(patientTitled(en, 'Sam', null), 'Mr. Sam');
    });

    test('patient in Arabic: أ/ for men and women', () {
      expect(patientTitled(ar, 'محمود', 'male'), 'أ/ محمود');
      expect(patientTitled(ar, 'فاطمة', 'female'), 'أ/ فاطمة');
      expect(patientTitled(ar, 'سامي', null), 'أ/ سامي');
    });

    test('doctor and physiotherapist: Dr. and د/', () {
      expect(doctorTitled(en, 'Sara Ali'), 'Dr. Sara Ali');
      expect(doctorTitled(ar, 'سارة علي'), 'د/ سارة علي');
    });

    test('a name that already has a title gets no second one', () {
      for (final name in [
        'Dr. Mona Adel',
        'dr Mona',
        'د. منى',
        'د/ منى',
        'دكتور كريم',
        'Mrs. Fatma',
      ]) {
        expect(doctorTitled(en, name), name);
        expect(patientTitled(ar, name, 'female'), name);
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
        'Good morning, Mr. Mahmoud',
      );
      expect(
        homeGreeting(en, patient('Fatma Hassan', 'female'), at),
        'Good morning, Mrs. Fatma',
      );
    });

    test('Arabic patient: صباح الخير before noon, مساء الخير after', () {
      expect(
        homeGreeting(
          ar,
          patient('محمود عبد الله', 'male'),
          DateTime.utc(2026, 12, 31, 8),
        ),
        'صباح الخير يا أ/ محمود',
      );
      expect(
        homeGreeting(
          ar,
          patient('فاطمة حسن', 'female'),
          DateTime.utc(2026, 12, 31, 14),
        ),
        'مساء الخير يا أ/ فاطمة',
      );
    });

    test("the patient's time zone decides, not the phone's", () {
      // 09:30 UTC is 11:30 in Cairo (morning) but 15:00 in Kolkata.
      final at = DateTime.utc(2026, 12, 31, 9, 30);
      expect(
        homeGreeting(en, patient('Sam', null, zone: 'Africa/Cairo'), at),
        'Good morning, Mr. Sam',
      );
      expect(
        homeGreeting(en, patient('Sam', null, zone: 'Asia/Kolkata'), at),
        'Good afternoon, Mr. Sam',
      );
    });
  });
}
