# Runbook: VPN-Verbindung schlägt fehl

Dokument-ID RB-VPN-01, Version 2.3. Verantwortlich: Systembetrieb, Rolle Netzwerk-Team. Gilt für Mitarbeitende im Homeoffice und unterwegs.

## Wann gilt dieses Runbook?

Eine Person meldet, dass sich der VPN-Client nicht verbinden lässt oder die Verbindung nach kurzer Zeit abbricht.

## Schritt 1: Einordnen (höchstens 5 Minuten)

1. Ticket-Kategorie „Netzwerk > VPN“ setzen.
2. Nachfragen: Wie lautet die Fehlermeldung wörtlich? Seit wann tritt sie auf? Wurde ein anderes Netz getestet, etwa ein Mobilfunk-Hotspot?
3. Im Monitoring-Board die Kachel „VPN-Gateway“ prüfen. Ist sie rot, liegt eine Sammelstörung vor. Weiter bei Schritt 5.

## Schritt 2: Häufige Ursachen nach Fehlercode

| Code | Meldung | Maßnahme |
| --- | --- | --- |
| 812 | Zertifikat abgelaufen | Zertifikat im Selbstbedienungsportal erneuern. Es gilt 12 Monate. |
| 619 | Zeitüberschreitung | Heimrouter blockiert Port 4443/UDP. Im Client auf den Ausweichport 443/TCP umstellen. |
| 734 | Anmeldung abgelehnt | Konto nach 5 Fehlversuchen gesperrt. Der Service-Desk entsperrt nach Identitätsprüfung per Rückruf an die hinterlegte Nummer. |

## Schritt 3: Client neu einrichten

Client deinstallieren, Gerät neu starten und das Profil „corp-standard“ aus dem Software-Portal installieren. Dauer etwa 10 Minuten. Danach Verbindungstest und Ticket dokumentieren.

## Schritt 4: Eskalation

Ist das Problem nach 30 Minuten nicht gelöst, geht das Ticket an die Gruppe „Netzwerk-2nd-Level“ mit Priorität P3. Sind mehr als 10 Personen betroffen, gilt P2. Die Fristen stehen in der Eskalationsmatrix.

## Schritt 5: Sammelstörung

Das Gateway vpn-gw-01.example.com (192.0.2.10) antwortet nicht. Rufen Sie die Bereitschaft Netzwerk über die Alarmierungsliste. Die erste Statusmeldung an die Nutzer erfolgt innerhalb von 15 Minuten, danach alle 30 Minuten.

## Nicht tun

- Keine Passwörter oder Codes per Chat oder E-Mail erfragen.
- Zertifikate nicht per E-Mail verschicken.
- Keine Firewall-Regeln ohne Change ändern.
