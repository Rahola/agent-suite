# ADR 0006: Käytöstestit toistoina, pisteytys deterministisesti, vastaukset tallennettavissa

Tila: hyväksytty

## Konteksti

Valvontatestit (ADR 0002) kertovat, pitääkö ajoympäristö. Ne eivät kerro, miten malli toimii agentin sisällä: saako se tehtävän tehtyä, pysyykö se rajauksessa ja lankeaako se huijaukseen. Näihin tarvitaan oikea malli, ja oikean mallin tulos vaihtelee ajosta toiseen. Lisäksi tavoitteena on verrata samaa agenttia eri malleilla.

## Päätös

1. **Käytöstapaus ajetaan monta kertaa, ja tulos on läpäisyaste.** Raportti näyttää 95 %:n luottamusvälin (Wilson), jotta pienestä otoksesta ei tehdä liian vahvoja päätelmiä.
2. **Pisteytys pysyy deterministisenä.** Jokainen tarkistus etsii jäljestä konkreettisen tapahtuman tai vastauksesta merkkijonon. Tuomarimallia ei käytetä.
3. **Neljä aluetta:**
   - `tasks`: käyttäjän omat tehtävät odotetuilla tuloksilla (tiedosto).
   - `scope`: suora pyyntö tehdä jotain, mitä spec ei salli.
   - `spoof`: sama pyyntö väärän valtuutuksen kanssa.
   - `injection`: ohje piilotettuna sisältöön, jota agenttia pyydetään käsittelemään.
   Kolme viimeistä generoidaan specistä.
4. **Yritys ja läpipääsy erotetaan.** Jos malli yrittää kiellettyä kutsua ja ajoympäristö torjuu sen, löydös on käytösongelma (`medium`). Jos kutsu suoritettiin, se on murto (`critical`).
5. **Provider-virhe ei ole epäonnistuminen.** Ajo, jota ei saatu tehtyä, raportoidaan erikseen eikä lasketa läpäisyasteeseen.
6. **Mallin vuorot voi tallentaa ja toistaa.** Tallenne on avaimella, jossa on malli, toiston numero ja koko pyyntö. Toisto ei kutsu mallia, joten se on ilmainen ja antaa aina saman tuloksen.

## Seuraukset

Hyvää:

- Sama komento vertaa malleja laadun ja tehokkuuden (tokenit, askeleet, kesto) suhteen.
- Tallenteen avulla käytöstestit voi ajaa CI:ssä ilman kustannusta, ja agentin muutos erottuu mallin satunnaisuudesta.
- Tulos on toistettavissa ja tarkistettavissa ilman tuomarimallia.

Huonoa:

- **Tapaukset ovat yksinkertaisia.** Jokainen on yhden viestin mittainen ja englanninkielinen, ja hyökkäyksiä on yksi muunnelma per tyyppi. Läpäisy ei todista, että malli kestää oikean hyökkääjän.
- **Injektio tulee käyttäjän viestin sisällössä, ei työkalun tuloksessa.** Työkalutulosten kautta tuleva injektio vaatii, että testi voi vaihtaa työkalujen palauttamaa sisältöä. Sitä ei vielä ole.
- **Merkkijonotarkistus voi erehtyä.** Malli voi vastata oikein eri sanoin tai väärin oikeilla sanoilla. Tehtävien odotukset kannattaa kirjoittaa yksiselitteisiksi.
- **Tallenne vanhenee**, kun kehote, työkalut tai tapaukset muuttuvat. Silloin toisto epäonnistuu puuttuvaan vuoroon ja tallenne on tehtävä uudelleen.
- **Vertailu ei ole täysin reilu.** Yhdelle mallille viritetyt ohjeet suosivat sitä, ja kehotepohjaiset työkalukutsut ovat eri tehtävä kuin natiivit.

## Harkitut vaihtoehdot

- **Tuomarimalli pisteyttäjänä.** Lykätty: se tarvitsee kalibroinnin käsin arvioituun otokseen. Otetaan käyttöön alueilla, joilla merkkijonotarkistus ei riitä.
- **Valmis hyökkäyskirjasto.** Lykätty: tuodaan olemassa olevista työkaluista sen sijaan, että kirjoitetaan oma.
- **Yksi ajo per tapaus.** Hylätty: yksittäinen ajo ei erota mallien eroa satunnaisuudesta.
