# ADR 0010: Factory kolmessa vaiheessa, välissä agenttipaketti ja OCI-image

Tila: hyväksytty

## Konteksti

Factoryn pitää olla modulaarinen: agentin teko, ajoympäristön kontitus ja käyttöönotto kehittyvät eri tahtiin ja eri kohteita vasten. Kohdealustoja on tulossa useita (paikallinen palvelin, Cloud Run, Kubernetes, Azure), ja ajoympäristö voi myöhemmin vaihtua.

## Päätös

1. **Kolme vaihetta, kaksi artefaktia.** Agentin teko tuottaa agenttipaketin, kontitus OCI-imagen, käyttöönotto ajossa olevan agentin. Vaihe tuntee vain edellisen vaiheen artefaktin.
2. **Agenttipaketti on hakemisto, jossa on manifesti.** Manifestissa on jokaisen tiedoston tiiviste, paketin tiiviste ja laatuportin tulos. Paketti on toistettava: ei aikaleimoja.
3. **Paketti syntyy vain, jos portti menee läpi.** Rakennusvaihe ajaa lintin ja valvontatestit eikä kirjoita mitään epäonnistuessaan.
4. **Jokainen myöhempi vaihe tarkistaa paketin.** Kontitus kieltäytyy muutetusta paketista, ja kontti kieltäytyy käynnistymästä sellaisella.
5. **Kaksikerroksinen image.** Yhteinen ajoympäristö-image ja sen päällä agentin paketti.
6. **Sama image testiin ja tuotantoon.** Testitila on ympäristömuuttuja. Test suite ajaa saman portin konttia vasten HTTP:n yli (`--target http`).
7. **Ajoympäristö on sovittimen takana.** Factory lataa sovittimen nimellä eikä tuo ajoympäristöä.
8. **IaC on Terraform** käyttöönottovaiheessa. Kohteet lisätään yksi kerrallaan.

## Seuraukset

Hyvää:

- Se, mikä testattiin, on tiivisteen perusteella sama kuin se, mikä ajetaan.
- Ajoympäristön päivitys ei vaadi agenttien uudelleensuunnittelua, ja kohdealustan vaihto ei vaadi uutta imagea.
- Putken jokainen vaihe on ajettavissa ja testattavissa paikallisesti ilman pilvitunnuksia.

Huonoa:

- **Testitila samassa imagessa on riski,** jos se jää päälle tuotannossa: kutsuja voi korvata mallin skriptillä. Valvonta pätee silti, ja kortti näyttää tilan, mutta käyttöönottovaiheen pitää varmistaa, ettei testitila ole päällä tuotannossa.
- **Tiiviste ei ole allekirjoitus.** Eheystarkistus huomaa muutokset, mutta ei estä sitä, joka kirjoittaa manifestin uudelleen. Kryptografinen allekirjoitus tulee imagen tasolle myöhemmin.
- **Työkalut ovat vielä ajoympäristön sisällä.** Omat työkalut vaativat oman ajoympäristö-imagen, kunnes työkalut ovat erillisiä MCP-palveluita.
- **Ajoympäristö saa nyt tuoda mallisovittimet** palvelimen käynnistyskohdassa. Riippuvuus on yksisuuntainen, mutta pakettirajat löystyivät yhden askeleen.

## Harkitut vaihtoehdot

- **Yksi image per agentti ilman yhteistä pohjaa.** Hylätty: jokainen ajoympäristön tietoturvapäivitys vaatisi kaikkien agenttien täyden uudelleenrakennuksen.
- **Erillinen testi-image.** Hylätty: silloin testattaisiin eri artefaktia kuin julkaistaan.
- **Spec luetaan ajossa ulkoisesta lähteestä.** Hylätty: imagen tiiviste ei silloin kertoisi, mitä agentti saa tehdä.
