# ADR 0004: Mallit profiilien takana, kolme pääsytapaa

Tila: hyväksytty

## Konteksti

Test suiten seuraava vaihe vertaa samaa agenttia eri malleilla. Malleihin pääsee kolmella eri tavalla, joilla on eri tunnukset, kustannukset ja rajoitteet: tarjoajan rajapinta API-avaimella, paikallinen malli (Ollama) ja kuukausitilaus, johon ei kuulu API-avainta.

## Päätös

1. **Oma paketti `agent-providers`**, joka riippuu vain sopimuksesta. Ajoympäristö ei tunne sitä; se saa valmiin `ModelProvider`-olion.
2. **Malliin viitataan merkkijonolla `profiili:malli`.** Profiili kertoo, miten malliin päästään. Valmiit profiilit kattavat yleisimmät tapaukset, ja YAML-tiedosto lisää tai muuttaa niitä.
3. **Kolme sovitinta:**
   - Claude-rajapinta virallisen SDK:n kautta.
   - OpenAI-yhteensopiva rajapinta suoralla HTTP:llä. Kattaa OpenAI:n, Mistralin, Ollaman ja useimmat muut.
   - Komentorivisilta tilauksille: ajaa tarjoajan oman työkalun tekstimallina.
4. **Kehotepohjainen työkaluprotokolla** tekstimalleille (tilaukset ja paikalliset mallit ilman työkalutukea). Tila kirjataan, koska se ei ole vertailukelpoinen natiivien työkalukutsujen kanssa.
5. **Avaimet vain ympäristömuuttujissa.** Profiili nimeää muuttujan. Avainkenttää ei ole.
6. **Elävä yhteensopivuustesti** (`agent-providers check`) on edellytys sille, että malli otetaan vertailuun.

## Seuraukset

Hyvää:

- Uusi OpenAI-yhteensopiva tarjoaja on muutaman rivin profiili, ei koodia.
- Sama komento toimii avaimella, paikallisesti ja tilauksella.
- Sovittimet on testattu ilman verkkoa väärennetyllä kuljetuskerroksella.

Huonoa:

- Tilaussilta on hidas, kuluttaa tokeneita ja riippuu tarjoajan työkalun valitsimista ja käyttöehdoista. Se sopii kokeiluun, ei jatkuvaan mittaukseen.
- OpenAI-yhteensopivuus on käytännössä murteita. Poikkeamat hoidetaan profiilin `params`-kentällä, ja jos se ei riitä, tarjoaja tarvitsee oman sovittimen.
- Sopimus kasvoi kahdella kentällä (`finish_reason`, `provider_state`).

## Harkitut vaihtoehdot

- **Yleiskirjasto kaikille tarjoajille (esim. LiteLLM).** Hylätty toistaiseksi: iso riippuvuus kahden pienen sovittimen tilalle, eikä se ratkaise tilauksia. Voidaan lisätä yhtenä profiilityyppinä, jos tarjoajien määrä kasvaa.
- **Tilauksen tunnisteen käyttö suoraan rajapintaa vasten.** Hylätty: tarjoajien ehdot eivät salli sitä. Silta käyttää vain tarjoajan omaa työkalua.
- **Tarjoajien omat SDK:t kaikille.** Hylätty: OpenAI-yhteensopiva muoto on yksi sovitin monelle, ja suora HTTP pitää pyynnön muodon näkyvänä.
