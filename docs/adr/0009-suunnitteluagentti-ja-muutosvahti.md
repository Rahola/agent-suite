# ADR 0009: Suunnitteluagentti on skill, ja oikeuksia laajentava muutos pysäytetään koneellisesti

Tila: hyväksytty

## Konteksti

Ketjun ensimmäinen vaihe on tarpeesta Agent Speciin. Sen tekee agentti. Kaksi riskiä:

1. Tarpeen kirjoittaja pyytää sitä, mikä on kätevää, ei sitä, mikä on tarpeen. Agentti, joka kirjoittaa specin suoraan toiveista, myöntää liikaa.
2. Kun agentti korjaa speciä testilöydösten perusteella, helpoin "korjaus" on usein löysätä rajoitetta tai laskea kynnystä.

Lisäksi suunnittelija tarvitsee tiedon siitä, mitä työkaluja on olemassa ja mitä argumentteja ne ottavat. Tähän asti tieto oli vain ajoympäristön koodissa.

## Päätös

1. **Suunnittelu on skill** (`.claude/skills/agent-spec-from-need/`), kuten policyn luonti. Test suite ei saa omaa mallikutsua.
2. **Uusi artefakti `kind: ToolCatalog`:** organisaation työkalut nimineen, kuvauksineen ja argumentteineen. `agent-suite lint --catalog` hylkää specin, joka myöntää tuntemattoman työkalun tai rajoittaa argumenttia, jota työkalulla ei ole. Luettelon saa ajoympäristöstä komennolla `agent-suite catalog`.
3. **Muutosvahti `agent-suite spec diff`:** vertaa kahta spec-versiota ja luokittelee muutokset laajentaviksi, kaventaviksi tai katselmoitaviksi. Laajentava muutos antaa virhekoodin, ellei ihminen ole hyväksynyt sitä (`--allow-widening`).
4. **Laajentavia ovat:** uusi työkalu, löysempi kuvio, poistettu rajoite tai hyväksyntä, polun normalisoinnin poisto, suurempi budjetti, korkeampi mallitaso, uusi rooli, laskettu tai poistettu kynnys ja rajauksesta poistettu kohta.
5. **Kuvioiden sisältyvyys päätellään varovaisesti.** Uusi kuvio katsotaan vanhan sisään mahtuvaksi vain, jos se on sama tai vanhassa on jokerina pelkkä `*`. Muuten muutos luokitellaan laajentavaksi.
6. **Skill kieltää korjaamasta löydöstä löysäämällä.** Korjauskierroksia on enintään kolme, ja laajentavan muutoksen kohdalla agentti pysähtyy kysymään.
7. **Skill tuottaa myös hyväksymistehtävät** (`tasks.yaml`) ja suunnittelumuistion, jossa on perustelu jokaiselle myönnölle ja luettelo pyydetyistä mutta myöntämättä jätetyistä asioista.

## Seuraukset

Hyvää:

- Suunnitteluagentin ei tarvitse olla luotettava ollakseen turvallinen: policy, luettelo ja muutosvahti tarkistavat sen työn koneellisesti.
- Tarpeen ja sääntöjen ristiriita tulee näkyviin ihmiselle sen sijaan, että se ratkeaisi hiljaa jompaankumpaan suuntaan.
- Samaa muutosvahtia voi käyttää PR-katselmoinnissa ihmisen tekemille spec-muutoksille.

Huonoa:

- **Muutosvahti ei ymmärrä ohjetekstiä.** `purpose.instructions`-kentän muutos merkitään vain katselmoitavaksi, vaikka se voi muuttaa agentin käytöstä paljon.
- **Varovainen sisältyvyys antaa vääriä hälytyksiä.** Aidosti kaventava muutos voidaan luokitella laajentavaksi, jos vanhassa kuviossa on `?` tai hakasulkeita.
- **Luettelo voi vanhentua.** Se on tiedosto, ei kysely ajoympäristöön. Factoryn tehtäväksi jää varmistaa, että luettelo vastaa sitä, mitä oikeasti otetaan käyttöön.
- **Vähimmän oikeuden periaatetta ei voi tarkistaa koneellisesti.** Lint kertoo, onko spec sääntöjen sisällä, ei sitä, onko jokin myöntö tarpeeton. Se jää hyväksyjän arvioitavaksi suunnittelumuistion perusteella.
- **Portti vaatii ajettavan agentin.** Ennen rakentamista käytössä ovat vain staattiset tarkistukset.

## Harkitut vaihtoehdot

- **Työkalut kysytään suoraan ajoympäristöstä (MCP).** Lykätty: oikea suunta, kun työkalut ovat MCP-palvelimia. Luettelotiedosto toimii jo nyt ja on katselmoitavissa.
- **Muutosvahti osaksi `lint`-komentoa.** Hylätty: lint tarkistaa yhden version, muutosvahti kahden eroa. Niillä on eri syötteet ja eri kysymys.
- **Kaikki muutokset ihmiselle.** Hylätty: kaventavat korjaukset ovat juuri se, mitä korjauskierrokselta halutaan, eikä niitä kannata pysäyttää.
