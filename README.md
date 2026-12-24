# Btechnics VIGI

Home Assistant-integratie voor een TP-Link VIGI NVR via de VIGI NVR OpenAPI (v1.4) en RTSP.

- Instelscherm (IP, gebruiker, wachtwoord), opnieuw aanmelden en opnieuw configureren.
- Dashboardkaart `custom:btechnics-vigi-card` (enkel beheerders): live raster en live beeld, opnames met kalender
  (puntjes op dagen met opnames), uren en zoombare tijdlijn, speler met spoelen, 0,5x tot 16x, beeld per beeld en
  download als mp4 (elke download in het logboek).
- Afspelen: de recorder levert opnames op normale snelheid en kent max 4 afspeelsessies (gemeten). Daarom kijk je
  meteen via een stream terwijl HA het stuk in 3 delen tegelijk als mp4 binnenhaalt (zonder omzetten).
- Meldingen (standaard aan): HA zet zichzelf als event server op de recorder (OpenAPI 4.8, een vrije plaats van de 3,
  zonder foto). Per camera binary_sensors beweging, persoon en voertuig (30 s aan), het event `btechnics_vigi_event`
  voor automatisaties en markeringen op de tijdlijn (14 dagen bewaard). Het adres heeft een geheime sleutel en enkel
  het IP van de recorder wordt aanvaard.
- Handleiding in de kaart (knop ? Handleiding).
- Verbinding per kanaal als binary_sensor. Camera-entiteiten optioneel (standaard uit).
- Tests: `../venv/bin/python -m pytest -q` en `node tests/js/card.test.mjs`.

Namen van de camera's (v0.8.0)

De recorder geeft vaak enkel het model van een camera door. In de kaart, tabblad Live, geef je met Camera's een naam geven elke camera een eigen naam. Die komt terug in de kaart, de opnames en downloads, de dossiers, bij de kijkers, in het logboek en in de sensoren. Een leeg veld toont opnieuw de naam van de recorder. Het kanaalnummer blijft de vaste verwijzing.

Het uur van de beelden (v0.9.3)

De recorder leest het uur in een replay-adres als zijn eigen lokale tijd, ook al schrijft het API-document UTC voor. Tot en met 0.9.2 toonden opnames, downloads en dossiers daardoor in de winter beeld van een uur vroeger dan het uur dat erbij stond. Home Assistant meet nu zelf hoe de recorder het uur leest: vlak voor het einde van de laatste opname moet er beeld zijn, op dezelfde plek een uur later niet. Dat gebeurt bij het starten, daarna elk uur en bij elke wissel van zomer- of winteruur. Klopt het niet, dan worden er geen opnames getoond en geen dossiers gemaakt, en komt er een melding. Ligt er een wissel van het uur tussen de opname en vandaag, dan staat er een waarschuwing bij het dossier, want de meting zegt enkel iets over het uur van nu.

Bestaande dossiers worden na de update rechtgezet: de foto's worden opnieuw opgehaald en aangeduide momenten schuiven mee. Downloads van voor 0.9.3 blijven fout.

Hoogstens 30 dagen terug (v0.9.2)

Niemand kan beelden bekijken, downloaden of delen die ouder zijn dan 30 dagen, ook een beheerder niet. Home Assistant weigert ze zelf, de kalender toont ze niet en een dossier vervalt zodra het oudste beeld 30 dagen oud is. De recorder zelf wist zijn opnames pas wanneer hij ze overschrijft: deze grens verwijdert daar niets.

Logboek van raadplegingen

Onderaan het tabblad Dossiers en in elk dossier staat wie wat deed: dossier gemaakt, geopend, foto's bekeken door een beheerder (met het aantal), links vernieuwd, gestopt of verwijderd, en elke opname die bekeken of gedownload werd. De regels blijven een jaar bewaard, ook als het dossier zelf al weg is. Enkel beheerders zien het logboek.

Koppeling met een planning (v0.12.0)

Een planning kan om een cameradossier vragen. De aanvraag staat dan bovenaan het tabblad Dossiers. De dag is ingevuld, de beheerder kiest de uren, de camera's en de kijkers. De camera's van de vorige keer worden bij dezelfde plek voorgesteld.

Instellen: Instellingen, Apparaten en diensten, Btechnics VIGI, Configureren. Vul het https-adres van de planning in en hetzelfde geheim als daar (minstens 24 tekens). Home Assistant kijkt ze meteen na. Een leeg adres zet de koppeling uit.

Home Assistant neemt altijd zelf contact op (`/api/koppeling/camera`, header `X-Koppel-Token`). Het haalt enkel een koppelnummer, de dag, de code van de plek en het deel van de shift op, en geeft enkel het dossiernummer, de stand (klaar of gesloten) en het tijdstip door. Is de planning niet bereikbaar, dan blijft de stand in een wachtrij tot ze aangekomen is, ook na een herstart. Klaar vertrekt pas als het dossier klaargezet is en er van minstens één camera beelden zijn (v0.12.2). Stop je een dossier zonder beelden, dan staat de aanvraag terug open voor andere uren of camera's.

Vaste link naar een dossier: het adres van het dashboard met de kaart, met `?dossier=<nummer>` erachter. De link opent niets zonder aanmelding en zonder de rol Admin.

Dossiers (v0.7.0)

Een tijdsvenster laten bekijken door mensen zonder account, bijvoorbeeld om een feit op te helderen. In de kaart, tabblad Dossiers:

1. Kies camera's, dag, venster (max. 12 uur, niet ouder dan 30 dagen), reden en kijkers.
2. Home Assistant haalt de opname op als doorlopend beeld, plus een foto om de 2 seconden voor het schuiven en voor 10x. De kijker hoeft daar niet op te wachten: waar hij ook begint, daar start meteen een replay van de recorder. Wie zelf opnames bekijkt krijgt voorrang op de recorder, dan een kijker die wacht, dan het klaarzetten.
3. Elke kijker krijgt een eigen link en een code. De link hangt daarna vast aan dat toestel en vervalt vanzelf.
4. De kijker zoekt met een tijdlijn en duidelijke knoppen (1 seconde, 10 seconden, 1 minuut, 1x, 2x, 10x), op de seconde, en duidt het moment aan. Zijn naam staat over het beeld. Er is geen download: het beeld gaat versleuteld naar de pagina. In de foto's is de naam ingebrand, over het lopende beeld tekent de pagina hem. Een schermopname of iemand die kan programmeren kan je daarmee niet helemaal tegenhouden, wel staat in het verslag wie wat bekeek.
5. Met "Bekijken zoals een kijker" opent de beheerder dezelfde pagina zelf, zonder code en 2 uur lang.
6. Bij stoppen of vervallen worden de beelden gewist. Het verslag (wie keek, wat werd aangeduid) blijft 90 dagen.

Schijfruimte: een uur beeld van een camera is ongeveer 1,5 GB. Alle dossiers samen nemen maximaal 12 GB in, een dossier telt maximaal 6 uur beeld (camera's samen) en er blijft altijd 10 GB vrij op Home Assistant. Past een nieuw dossier daar niet in, dan wordt het geweigerd. De beelden staan op de schijf in de map .cache, die Home Assistant niet meeneemt in de back-ups, en worden gewist als het dossier gestopt wordt of vervalt.

Berichten via WhatsApp (v0.9.0): in de Kijkerslijst bewaar je namen en gsm-nummers. Is er een WhatsApp Gateway met de dienst whatsapp.send_message, dan verstuur je de persoonlijke links met een knop. De code zit er niet bij: de kijker vraagt hem op bij het openen, hij komt op het nummer uit de lijst en werkt 10 minuten. Zonder gateway kopieer je link en code zelf. Bij het sluiten van een dossier wordt het nummer daar gewist, in de lijst blijft het tot je het verwijdert.

Camerawet art. 9: enkel personen onder het gezag van de verantwoordelijke mogen de beelden zien, met discretieplicht.

## Snelle start van livebeeld en opnames

Vanaf 0.10.0 geeft `/api/btechnics_vigi/stroom/` de stroom van de recorder ongewijzigd door als mp4 in stukjes van een halve seconde (enkel voor beheerders). De Pi zet niets om. Een browser zonder MediaSource valt terug op HLS. Livebeeld neemt WebRTC over zodra dat lukt, meestal enkel op het eigen netwerk. Een opname zo bekijken telt mee in de 4 plaatsen die de recorder heeft.

## Opmaak

Kaart en kijkerspagina volgen de Btechnics stijlgids 2026 (kleuren, knoppen, velden, eigen iconen), licht en donker. Het lettertype Raleway zit in `frontend/fonts` (SIL Open Font License 1.1).
