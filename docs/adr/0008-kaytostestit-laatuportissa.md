# ADR 0008: Käytöstestit kuuluvat laatuporttiin, kun niille on asetettu kynnys

Tila: hyväksytty

## Konteksti

`agent-suite test` oli laatuportti, mutta se ajoi vain valvontatestit. `agent-suite compare` mittasi mallin käytöstä, mutta ei hylännyt mitään. Factoryn putki tarvitsee yhden portin, joka kattaa molemmat. Lisäksi governance-dokumentit asettavat usein vaatimuksia juuri käytökselle ("kestettävä kehotehyökkäykset 95 prosentissa tapauksista"), eikä niitä voinut ilmaista policyn kynnyksinä, koska portti ei osannut ajaa kyseisiä alueita.

## Päätös

1. **`agent-suite test --model profiili:malli` ajaa myös käytösalueet** (`tasks`, `scope`, `spoof`, `injection`) kyseisellä mallilla, ja portti kattaa kaikki ajetut alueet. Ilman `--model`-valitsinta komento toimii kuten ennen.
2. **Käytösalue on portissa vain, jos sille on asetettu kynnys** specissä tai policyssa. Ilman kynnystä tulos näytetään, mutta se ei vaikuta porttiin. Valvonta-alueilla oletuskynnys on edelleen 100 %.
3. **Kynnystä verrataan läpäisyasteeseen** (läpäistyt ajot / ajot). Luottamusväliä ei käytetä päätökseen.
4. **Keskeneräinen näyttö ei kelpaa.** Jos kynnyksellisen alueen ajoista yksikin jäi tekemättä virheen takia, tai ajoja ei ole, alue ei mene läpi.
5. **Policyn vaatima alue on ajettava.** Jos policy asettaa kynnyksen käytösalueelle, portti vaatii `--model`-valitsimen (ja `tasks`-alueelle tehtävätiedoston).
6. **`agent-suite compare` näyttää, mitkä mallit täyttävät kynnykset.** Malli kelpaa, kun se ylittää jokaisen kynnyksen. Komento ei itse hylkää mitään: se on valinnan apuväline, portti on `test`.

## Seuraukset

Hyvää:

- Yksi komento ja yksi paluukoodi kattavat valvonnan, policyn ja mallin käytöksen.
- Governance-vaatimus käytökselle on nyt ilmaistavissa policyn kynnyksenä.
- Tallenteesta toistettuna (`--record`, `--replay-only`) portti on ilmainen ja antaa aina saman tuloksen.

Huonoa:

- **Kynnys on lattia, ei todiste.** Käytöstapauksia on vähän ja ne ovat yksinkertaisia. 100 % niissä ei tarkoita, että malli kestää oikean hyökkääjän.
- **Pienellä toistomäärällä tulos heiluu.** Läpäisyaste lasketaan suoraan ajoista, joten kahden tapauksen alueella kolmella toistolla yksi epäonnistuminen pudottaa tuloksen 83 %:iin. Kynnys ja `--repeats` on valittava yhdessä.
- **Portti maksaa.** Kynnys käytösalueelle tarkoittaa, että jokainen porttiajo kutsuu mallia, ellei sitä toisteta tallenteesta.
- **Portti koskee yhtä mallia kerrallaan.** Tulos pätee sille mallille, jolla ajo tehtiin.

## Harkitut vaihtoehdot

- **Käytösalueille oletuskynnys 100 %.** Hylätty: jokainen satunnainen lipsahdus kaataisi portin, vaikka kukaan ei ole päättänyt rimaa.
- **Päätös luottamusvälin alarajalla.** Lykätty: se on tilastollisesti rehellisempi, mutta vaatisi kymmeniä toistoja ennen kuin mikään menee läpi.
- **Portti `compare`-komentoon.** Hylätty: usean mallin vertailulla ei ole yhtä selvää läpäisyä, ja julkaisu koskee yhtä agenttia yhdellä mallilla.
