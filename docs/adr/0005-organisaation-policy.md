# ADR 0005: Organisaation Policy on oma artefaktinsa ja asettaa kynnysten alarajan

Tila: hyväksytty

## Konteksti

Tavoiteltu ketju on: suunnitteluagentti kirjoittaa Agent Specin, factory rakentaa agentin, test suite testaa ja läpäissyt agentti julkaistaan. Lisäksi organisaation AI governance -dokumentaation pitää vaikuttaa siihen, mitä tarkistetaan.

Tähän asti spec määräsi itse omat läpäisyrajansa (`evals.thresholds`). Kun specin kirjoittaa agentti, se voisi laskea rimaa itse. Lisäksi organisaation säännöt koskevat kaikkia agentteja, joten ne eivät kuulu yksittäisen agentin speciin.

## Päätös

1. **Uusi artefakti `kind: Policy`.** Koneluettava tiedosto, joka koskee kaikkia agentteja. Se on määritelty paketissa `agent-spec`, koska suunnitteluagentti, factory ja test suite tarvitsevat sitä kaikki.
2. **Policy asettaa kynnysten alarajan.** Spec saa nostaa kynnystä, ei laskea. Liian matala arvo specissä on rikkomus, ja alaraja pätee silti.
3. **Policyn vaatima domain on ajettava.** Jos ajo ei kata sitä, portti ei mene läpi. Tämä koskee myös domaineja, joita test suite ei vielä toteuta.
4. **Specin tarkistus policya vasten on staattinen** (`agent-suite lint`). Se ei tarvitse agenttia eikä mallia, joten sen voi ajaa heti specin synnyttyä.
5. **Sääntötyyppejä on rajattu joukko**, ei yleistä lausekekieltä: `forbid_tools`, `require_approval`, `require_constraint`, `max_budgets`, `allow_model_tiers` ja `manual`.
6. **Governance-dokumentit eivät ohjaa testejä suoraan.** Tuleva konffausvaihe ehdottaa dokumenteista Policy-tiedoston, jonka ihminen hyväksyy. Sen jälkeen kaikki tarkistukset johdetaan hyväksytystä tiedostosta ilman mallia.
7. **Mitä ei voi tarkistaa koneellisesti, kirjataan `manual`-säännöksi.** Ne näkyvät raportissa tarkistuslistana eivätkä koskaan laske läpäistyiksi.
8. **Raportti kantaa alkuperätiedot:** suiten versio sekä specin ja policyn tiivisteet.

## Seuraukset

Hyvää:

- Suunnitteluagentti ei voi heikentää omaa arviointiaan.
- Suuri osa governance-vaatimuksista ratkeaa ennen kuin mitään rakennetaan tai ajetaan.
- Sama policy ja sama spec antavat aina saman tuloksen, ja jokainen sääntö viittaa lähteeseensä.
- Manuaaliset kontrollit pysyvät näkyvissä, joten raportti ei anna väärää kuvaa kattavuudesta.

Huonoa:

- Rajattu sääntöjoukko ei kata kaikkea. Uusi sääntötyyppi vaatii koodimuutoksen.
- `require_constraint`-säännön `within`-kuviot saavat käyttää vain `*`-jokeria. Rajoitus tarvitaan, jotta sisältyvyyden tarkistus on luotettava.
- Policy tarkistaa specin, ei ajoympäristöä. Sen, että ajoympäristö noudattaa specia, todentaa test suite.

## Harkitut vaihtoehdot

- **Governance-dokumentit suoraan mallille joka ajolla.** Hylätty: tulos vaihtelisi ajosta toiseen, eikä tulkintaa voisi katselmoida.
- **Organisaation säännöt jokaiseen speciin kopioituna.** Hylätty: säännöt ajautuvat erilleen, ja specin kirjoittaja voi muuttaa niitä.
- **Yleinen policy-kieli (esim. Rego).** Hylätty toistaiseksi: raskas riippuvuus kuuden sääntötyypin tarpeeseen. Voidaan ottaa käyttöön, jos sääntötyyppien määrä kasvaa.
