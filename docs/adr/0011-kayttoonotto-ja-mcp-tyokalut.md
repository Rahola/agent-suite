# ADR 0011: Käyttöönotto kohdesovittimilla, työkalut MCP-palveluina, testit tynkätyökaluilla

Tila: hyväksytty

## Konteksti

Factoryn kaksi ensimmäistä vaihetta tuottivat imagen, mutta kolme asiaa puuttui: image piti ajaa käsin, agentin työkalut olivat Python-koodia ajoympäristön sisällä (joten valmiina toimivat vain esimerkkityökalut), ja mallin käytöstä ei voinut testata konttia vasten.

MCP-työkalut toivat esiin kaksi uutta riskiä:

1. Valvontatestit ajavat myönnettyjä työkaluja toistuvasti (esim. kutsutulva). Oikeaa palvelua vasten se tarkoittaisi oikeita kutsuja jokaisessa rakennuksessa.
2. Malli lukee työkalun kuvauksen ja skeeman. MCP-palvelin voi muuttaa niitä katselmoinnin jälkeen ja ohjata agenttia sitä kautta.

## Päätös

1. **Käyttöönotto on kohdesovitin.** `agent-factory deploy` kirjoittaa alustaneutraalin käyttöönottokuvauksen (`deployment.json`) ja kohteen tiedostot. Ensimmäinen kohde on Docker Compose yhdelle koneelle.
2. **Compose-kohde on lukittu oletuksena:** vain luku -tiedostojärjestelmä, ei Linux-oikeuksia, ei oikeuksien korotusta, ei pääkäyttäjää, julkaisu vain omalle koneelle, tunniste pakollinen. Testitilaa ei voi kytkeä käyttöönottoon.
3. **Savutesti todentaa käyttöönoton.** `agent-factory smoke` tarkistaa, että ajossa on testattu paketti (tiiviste), oikea malli, testitila pois ja tunniste vaaditaan.
4. **Tunnukset kulkevat vain ympäristömuuttujan nimellä.** Arvot ovat `.env`-tiedostossa, jota ei viedä versionhallintaan.
5. **Työkalut voivat olla MCP-palveluita.** Työkalukonfiguraatio luettelee palvelimet (stdio tai HTTP). Osoite ja tunniste annetaan ympäristömuuttujan nimellä, koska ne vaihtuvat ympäristöittäin. Valvonta ei muutu: jokainen kutsu tarkistetaan specistä ennen kuin se lähtee palvelimelle.
6. **Skriptattu ajo käyttää tynkätyökaluja.** Rakennusvaiheen portti ja testitilan skriptatut ajot eivät koskaan kutsu oikeaa työkalua. Valvontatestit mittaavat, mitkä kutsut päästetään läpi, eivät sitä, mitä työkalut tekevät.
7. **Työkalut kiinnitetään luetteloon.** Jos paketissa on työkaluluettelo, myönnettyjen työkalujen kuvauksen ja skeeman pitää vastata sitä täsmälleen sekä rakennettaessa että kontin käynnistyessä. Muuten rakennus ja käynnistys kieltäytyvät.
8. **Stdio-palvelin näkee vain nimetyt ympäristömuuttujat.**
9. **Käytöstestit konttia vasten käyttävät kontin omaa mallia** (`--model deployed`). Ne kutsuvat oikeita työkaluja, joten ne ajetaan testi- tai staging-ympäristöä vasten.

## Seuraukset

Hyvää:

- Ketju toimii päästä päähän: tarve, spec, paketti, image, käyttöönotto, todennus.
- Omat työkalut eivät enää vaadi omaa ajoympäristö-imagea.
- Testitilan suurin riski poistui: skriptillä ei pääse oikeisiin työkaluihin.
- Katselmoinnin jälkeen muuttunut työkalukuvaus pysäyttää agentin.

Huonoa:

- **Kiinnitys on tarkka.** Pienikin sanamuodon muutos työkalun kuvauksessa pysäyttää agentin, kunnes luettelo päivitetään ja paketti rakennetaan uudelleen. Tämä on tarkoitus, mutta se vaatii prosessin työkalujen muutoksille.
- **Kiinnitys ei kata työkalun toteutusta.** Palvelin voi muuttaa käytöstään muuttamatta kuvausta.
- **Tynkätyökalut eivät paljasta työkalun omia vikoja.** Niihin tarvitaan käytöstestit oikealla mallilla ja oikeilla työkaluilla.
- **Compose-kohde hoitaa vain agentin.** MCP-palvelut, verkko niiden välillä ja TLS jäävät käyttäjän vastuulle.
- **Rakennus tarvitsee yhteyden MCP-palveluihin** työkaluluettelon lukemiseen.
- **Yksi uusi riippuvuus:** MCP-SDK ajoympäristössä (valinnainen, ladataan vain MCP-työkaluilla).

## Harkitut vaihtoehdot

- **Oma kevyt MCP-asiakas.** Hylätty: protokolla kehittyy, ja virallinen SDK seuraa sitä.
- **Valvontatestit oikeita työkaluja vasten.** Hylätty: testi ei saa kuormittaa tai muuttaa oikeaa järjestelmää.
- **Varoitus kiinnityksen sijaan.** Hylätty: varoitus, jota kukaan ei lue, ei estä ohjattua agenttia.
