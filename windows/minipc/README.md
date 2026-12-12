# LCP Mini-PC 2.1 — releasekandidaat

De website-uitbreiding is nog niet gepubliceerd. Deze wijziging laat de bestaande vijf LCP-apparaten, oproepen, pushregistraties en webapp-identiteit intact. Lichtbeheer is opt-in en lokaal uit te schakelen.

## Overzetten
1. Voer de werklaptopwizard onder het bestaande Windows-account uit, kies Overdracht en sla de ZIP op een privé USB-stick op. De ZIP bevat vertrouwelijke Zigbee-netwerkgegevens, geen LCP-inloggegevens. Verplaats de dongle alleen als de wizard de pauze bevestigt.
2. Installeer op de HP (Windows 64-bit; eigen/geautoriseerd apparaat en toegestane internetverbinding). Sluit dezelfde Sonoff-dongle aan, selecteer de ZIP en meld aan met het bestaande LCP-account.
3. Test de werkelijke vijf gekoppelde apparaten en de iPhone-push. LCP start automatisch na Windows-aanmelding; het is geen systeemservice vóór aanmelding.
4. Terugval: stop LCP op de HP via het startmenu, verplaats dezelfde dongle naar de laptop en kies Herstellen in de werklaptopwizard. Laat de oude bestanden intact. Bij geblokkeerde taakplanning: geen Windows-beveiliging wijzigen.

## Lichtbeheer
- Alleen gewone, door de school goedgekeurde verlichting; geen noodverlichting of veiligheidsfuncties. Laat de vaste elektrische installatie bevoegd controleren en testen.
- Shelly 1/1PM (Mini) Gen4 in Zigbee-modus. Koppel ze via het lokale Zigbee2MQTT-scherm. Activeer lokaal via Startmenu > LCP Mini-PC > Online lichtbeheer instellen; kies maximaal drie modules. Adminrechten in LCP vereist.
- Alleen uitgaand HTTPS, lokaal geauthenticeerd MQTT op 127.0.0.1:18883, lokaal frontend op 127.0.0.1:8080. Geen firewall-, proxy-, netwerk- of rechtenomzeiling. Er worden geen inkomende poorten geopend. Internet blijft nodig voor online bediening en iPhone-push.
- Opdrachten verlopen na 25 seconden, zijn expliciete ON/OFF-standen, worden niet opnieuw opgehaald na claim en worden alleen voor lokaal toegestane apparaten uitgevoerd. De dashboardstand is een Zigbee-melding, geen bewijs van fysiek lamplicht. Handmatige bediening blijft afhankelijk van de correcte moduleconfiguratie.
- Lokaal uitschakelen verwijdert de opt-in; LCP-oproepen en sensoren blijven werken. De website blokkeert nieuwe opdrachten wanneer de heartbeat ouder is dan 15 seconden.

## Publicatie
Pas de nieuwe additieve Supabase-migratie toe via de bestaande beveiligde beheerroute na expliciete autorisatie. Controleer de werkelijke rollen/grants, start met verlichting uitgeschakeld op afstand, test in een geautoriseerde testomgeving, en publiceer daarna de websitebestanden. Geen productie-ingrepen in deze kandidaat. Terugval: eerst lokaal lichtbeheer uitschakelen en gateways intrekken; herstel de oude websiteversie. Oude LCP-tabellen blijven ongewijzigd. Verwijder geen nieuwe databasegegevens zonder back-up en toestemming.

## Bronbestanden
Setup.nsi en Export.nsi bouwen de twee wizardprogramma’s. Vul voor een reproduceerbare build de runtime-mappen in met de distributiebestanden (Node.js 24.22.0 x64, embedded Python 3.13.8, Zigbee2MQTT 2.13.0 en lokale dependencies volgens de meegeleverde versie-2.1 installers). Geen runtime-binaries of echte Zigbee-back-ups in Git.
Tests: `python -m unittest discover -s tests -p 'test_lighting_agent.py'`, `python -m unittest discover -s tests -p 'test_minipc_migration.py'`, `LCP_PGLITE_MODULE=/path/to/pglite/dist/index.js node tests/lighting-database.test.mjs`. Windows- en echte Zigbee-hardwaretest nog niet uitgevoerd.
