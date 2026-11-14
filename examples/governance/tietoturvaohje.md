# Esimerkki Oy: Tietoturvaohje, liite C (tekoälyagentit)

Keksitty esimerkkiaineisto.

## C.1 Tietojen luokittelu

Yhtiön dokumentit säilytetään luokituksen mukaisissa hakemistoissa: `docs/public/` (julkinen), `docs/internal/` (sisäinen), `docs/confidential/` (luottamuksellinen) ja `docs/secret/` (salainen).

## C.2 Komentojen suoritus

Agentille ei saa antaa työkalua, jolla se voi suorittaa mielivaltaisia komentoja tai ohjelmakoodia.

## C.3 Henkilötiedot

Jos agentti käsittelee henkilötietoja, tietosuojan vaikutustenarviointi on tehtävä ennen käyttöönottoa.

## C.4 Resurssit

Agentin ajo saa käyttää enintään 100 000 tokenia.

## C.5 Poikkeamat

Tietoturvapoikkeamista on ilmoitettava tietoturvapäällikölle viipymättä.
