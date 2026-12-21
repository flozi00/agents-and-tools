# Eskalationsmatrix Incident-Management

Dokument-ID PR-INC-02, Version 4.0. Verantwortlich: Leitung IT. Service-Zeiten: Montag bis Freitag 07:00 bis 18:00 Uhr. Außerhalb dieser Zeiten gilt für P1 die Rufbereitschaft.

## Prioritäten

| Priorität | Kriterium | Reaktion | Lösungsziel | Statusmeldung |
| --- | --- | --- | --- | --- |
| P1 | Geschäftskritisches System (Auftragsportal, E-Mail, Telefonie) ist ausgefallen oder mehr als 50 Personen können nicht arbeiten | 15 Minuten | 4 Stunden | alle 30 Minuten |
| P2 | Teilausfall, mehr als 10 betroffene Personen oder kein Workaround | 30 Minuten | 8 Stunden | alle 60 Minuten |
| P3 | Einzelne Person oder kleine Gruppe blockiert, Workaround vorhanden | 4 Stunden | 3 Arbeitstage | bei Änderung |
| P4 | Anfrage, Wunsch, Information | 1 Arbeitstag | 10 Arbeitstage | bei Abschluss |

## Rollen

- **Service-Desk-Schicht:** nimmt auf, ordnet ein, setzt die Priorität, informiert bei P1 und P2 den Incident Manager.
- **Incident Manager** (wöchentlich wechselnde Rolle): koordiniert bei P1 und P2, hält die Statusmeldungen ein, ruft bei Bedarf die Rufbereitschaft.
- **2nd Level:** Fachgruppen Netzwerk, Server, Anwendungen. Sie lösen technische Ursachen.
- **Leitung IT:** wird bei P1 sofort informiert, bei P2 nach 4 Stunden ohne Lösung.

## Eskalationsstufen

1. Stufe 1: Service-Desk bearbeitet innerhalb der Reaktionszeit.
2. Stufe 2: Fachgruppe, wenn nach 30 Minuten (P1, P2) oder 4 Stunden (P3) keine Lösung vorliegt.
3. Stufe 3: Leitung IT und Rufbereitschaft, wenn das Lösungsziel zu 75 Prozent verstrichen ist.

## Besondere Regeln

- Eine Sicherheitsvermutung (Phishing, Datenabfluss) wird immer mindestens als P2 behandelt und sofort an die Rufbereitschaft gemeldet.
- Nach jedem P1 ist innerhalb von 5 Arbeitstagen ein Incident-Bericht zu erstellen. Bei P2 auf Anforderung der Leitung IT.
- Prioritäten dürfen nur von Incident Manager oder Leitung IT gesenkt werden.
- Die Alarmierungsliste ist im Intranet unter „IT > Bereitschaft“ hinterlegt.
