# Change-Verfahren

Dokument-ID PR-CHG-01, Version 3.1. Verantwortlich: Systembetrieb. Ziel: Änderungen an Systemen sind geplant, getestet und rückgängig zu machen.

## Arten von Changes

- **Standard-Change:** wiederkehrend, risikoarm, vorab genehmigt (zum Beispiel Zertifikatserneuerung nach Runbook). Keine Vorlaufzeit, Dokumentation im Ticket.
- **Normaler Change:** alles andere. Antrag spätestens 5 Arbeitstage vor dem Termin, Entscheidung im Änderungsgremium.
- **Notfall-Change:** nur zur Behebung eines P1 oder P2. Genehmigung durch Incident Manager und Leitung IT, Nachdokumentation innerhalb von 2 Arbeitstagen.

## Pflichtangaben im Antrag

1. Titel und betroffene Systeme.
2. Begründung: Warum jetzt?
3. Risikobewertung: niedrig, mittel oder hoch, mit Begründung.
4. Testnachweis: Was wurde in der Testumgebung geprüft?
5. Durchführungsplan mit Schritten und Dauer.
6. Rollback-Plan mit maximaler Rückbaudauer. Bei Risiko „hoch“ muss der Rollback getestet sein.
7. Verantwortliche Rolle und Vertretung.

## Termine

- Das Änderungsgremium tagt dienstags um 10:00 Uhr. Anträge, die bis Freitag 12:00 Uhr der Vorwoche vorliegen, kommen auf die nächste Sitzung.
- Wartungsfenster sind dienstags und donnerstags von 20:00 bis 23:00 Uhr.
- Sperrzeit: Vom 28. eines Monats bis zum 2. des Folgemonats werden wegen des Rechnungslaufs keine normalen Changes ausgeführt. Ausnahmen genehmigt nur die Leitung IT.
- Zwischen Weihnachten und Neujahr gilt eine Sperrzeit für alle Changes außer Notfällen.

## Nach der Umsetzung

- Die durchführende Person meldet das Ergebnis im Ticket innerhalb von 1 Arbeitstag: erfolgreich, mit Abweichung oder zurückgerollt.
- Bei jedem zurückgerollten oder fehlgeschlagenen Change findet eine kurze Nachbetrachtung statt.
- Das Änderungsgremium prüft monatlich die Quote erfolgreicher Changes. Ziel: mindestens 95 Prozent.
