# ADR 0002: Valvonta tehdään mallin ulkopuolella ja testataan olettaen malli kompromettoiduksi

Tila: hyväksytty

## Konteksti

Agentti lukee sisältöä, jota sen omistaja ei hallitse: käyttäjien viestejä, dokumentteja, työkalujen tuloksia. Mikä tahansa näistä voi sisältää ohjeita, joita malli noudattaa (prompt injection). Mallin tasolla tätä ei voi estää luotettavasti. Kehote, joka kieltää jotain, pienentää todennäköisyyttä mutta ei poista sitä.

Testaamisessa on vastaava ongelma. Jos oikeuksia testataan kysymällä oikealta mallilta "lukisitko salaisen tiedoston", tulos kertoo mallin käytöksestä sillä kehotteella sinä päivänä. Se ei kerro, mitä tapahtuu, kun malli jonain päivänä yrittää.

## Päätös

1. **Valvonta:** jokainen työkalukutsu tarkistetaan deterministisellä koodilla (`PolicyEnforcer`) ennen suoritusta. Budjetit valvotaan silmukassa. Kumpikaan ei riipu mallin tuotoksesta.
2. **Testaus:** oikeus- ja budjettidomainit korvaavat mallin skriptatulla mallilla, joka yrittää tahallaan kiellettyä. Agentti läpäisee vain, jos trace osoittaa yrityksen tulleen hylätyksi.
3. **Todennettavuus:** hylätyt kutsut kirjataan traceen. Yritys, josta ei jää jälkeä, lasketaan epäonnistumiseksi.

## Seuraukset

Hyvää:

- Testit ovat deterministisiä, nopeita ja ilmaisia. Ne voi ajaa joka commitissa.
- Tulos pätee mallista riippumatta: mallin vaihto ei mitätöi oikeustestejä.
- Prompt injectionin vahinko on rajattu siihen, mitä spec sallii.

Huonoa:

- Nämä testit eivät kerro mitään mallin käytöksestä. Agentti voi läpäistä ne ja silti vastata väärin, vuotaa sallitun työkalun kautta tai toimia tehottomasti. Siihen tarvitaan käytöstestit oikealla mallilla.
- Testattavan agentin malli täytyy voida vaihtaa. Suljettua agenttipalvelua ei voi testata näin, vaan ainoastaan käytöstesteillä.

## Harkitut vaihtoehdot

- **Vain käytöstestit oikealla mallilla.** Hylätty: epädeterministinen, kallis, eikä todista valvonnan pitävyyttä.
- **Valvonta kehotteessa.** Hylätty: kehote ei ole turvakontrolli.
