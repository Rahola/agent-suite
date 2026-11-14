# ADR 0007: Policy luodaan governance-dokumenteista agentin skillillä, ja lainaukset tarkistetaan koneellisesti

Tila: hyväksytty

## Konteksti

ADR 0005 päätti, että governance-dokumentit eivät ohjaa testejä suoraan: niistä tehdään kerran Policy-tiedosto, jonka ihminen hyväksyy. Avoimeksi jäi, kuka tiedoston kirjoittaa ja miten varmistetaan, että se vastaa dokumentteja.

Dokumenttien tulkinta on kielimallin työtä. Kielimalli voi kuitenkin keksiä vaatimuksen, jota dokumentissa ei ole, tai muotoilla sen uudelleen niin, että merkitys muuttuu. Hyväksyjä luottaa lähdeviittaukseen, joten virheellinen viittaus on pahempi kuin puuttuva sääntö.

## Päätös

1. **Tulkinnan tekee agentti skillin ohjaamana**, ei test suiten sisäänrakennettu mallikutsu. Skill on tiedostossa `.claude/skills/policy-from-governance/`. Test suite pysyy deterministisenä eikä tarvitse mallia policyn käsittelyyn.
2. **Jokaisella säännöllä on `quote`: sananmukainen lainaus lähdedokumentista.** Komento `agent-suite policy sources` tarkistaa, että lainaus löytyy aineistosta. Tarkistus ohittaa kirjainkoon, rivinvaihdot ja Markdown-korostukset, mutta ei sanamuotoa.
3. **Skill jakaa vaatimukset neljään koriin:** automaattinen sääntö, testikynnys, manuaalinen kontrolli ja "ei koske agentteja". Jokainen vaatimus päätyy jäljitettävyysraporttiin, myös ne, joista ei tule sääntöä.
4. **Skill ei lisää policyyn mitään, mitä dokumentit eivät vaadi.** Yleiset hyvät käytännöt menevät raporttiin ehdotuksina.
5. **Ristiriidassa valitaan tiukempi arvo**, ja ristiriita kirjataan raporttiin.
6. **Vaikutus nykyisiin agentteihin raportoidaan** ajamalla `agent-suite lint` jokaiselle specille. Sääntöä ei löysennetä sen takia, että jokin agentti rikkoo sitä.
7. **Oletuspohja** (`agent-suite policy init`) on lähtökohta organisaatiolle, jolla ei ole omaa aineistoa. Sen säännöt viittaavat yleisiin viitekehyksiin (OWASP, EU AI Act, NIST AI RMF, GDPR).
8. **Tulos on ehdotus.** Skill ei kytke policya CI:hin eikä esitä sitä hyväksyttynä.

## Seuraukset

Hyvää:

- Keksitty tai uudelleenmuotoiltu vaatimus jää kiinni koneellisesti ennen kuin ihminen näkee ehdotuksen.
- Hyväksyjä saa yhden raportin: mitä valvotaan, mitä ei, mitkä agentit jäisivät kiinni ja mitä piti olettaa.
- Sama skill toimii millä tahansa agentilla, joka osaa lukea ohjeen ja ajaa komentoja.

Huonoa:

- **Lainauksen tarkistus todistaa vain, että lause on aineistossa.** Se ei todista, että sääntö seuraa lauseesta tai että säännön tyyppi ja työkalukuviot ovat oikein. Se jää hyväksyjän arvioitavaksi.
- **Kattavuutta ei voi tarkistaa koneellisesti.** Jos agentti ohittaa vaatimuksen kokonaan, mikään komento ei huomaa sitä. Jäljitettävyysraportti tekee puutteen näkyväksi vain, jos lukija vertaa sitä dokumenttiin.
- **Säännöt sitovat työkaluja nimen perusteella.** Jos organisaation työkalut eivät noudata nimeämiskäytäntöä, sääntö ei osu mihinkään.
- **PDF- ja Word-tiedostot on muunnettava tekstiksi ennen tarkistusta.** Muunnoksessa syntyvät virheet (tavutus, taulukot) voivat kaataa lainauksen tarkistuksen.
- **Oletuspohjan viittaukset viitekehyksiin ovat suuntaa antavia**, eivät oikeudellinen arvio.

## Harkitut vaihtoehdot

- **`agent-suite policy generate` omalla mallikutsulla.** Hylätty toistaiseksi: toisi test suiteen pakollisen malliriippuvuuden ja kehotteen, jota on vaikeampi katselmoida ja muokata kuin skilliä.
- **Ei lainauksia, vain viittaus kohtaan.** Hylätty: kohtaviittausta ei voi tarkistaa koneellisesti.
- **Semanttinen vastaavuustarkistus toisella mallilla.** Lykätty: se olisi tuomarimalli, joka vaatii kalibroinnin.
