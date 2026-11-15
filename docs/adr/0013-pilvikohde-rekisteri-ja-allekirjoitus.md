# ADR 0013: Cloud Run -kohde, rekisteri ja portaali, allekirjoitetut julkaisut

Tila: hyväksytty

## Konteksti

Factory pystyi ottamaan agentin käyttöön vain paikalliselle palvelimelle. Kolme asiaa puuttui ennen kuin putkea voi käyttää oikeassa ympäristössä:

1. Ensimmäinen pilvikohde, jolla nähdään, että sama image toimii kahdessa kohteessa ilman muutoksia.
2. Näkymä siihen, mitä agentteja on ajossa ja mitä ne osaavat (idea: [agenttiportaali](../ideas/agenttiportaali.md)).
3. Todiste siitä, että ajettava image on se, joka testattiin. Tiivisteet huomasivat vahingossa muuttuneen paketin, mutta eivät estäneet tahallista väärentämistä.

## Päätös

### Cloud Run

1. **Kohde tuottaa Terraform-juuren**, joka kutsuu factoryn mukana tulevaa moduulia `terraform/cloud-run`. Moduuli kopioidaan käyttöönottohakemistoon, joten hakemisto on itsenäinen.
2. **Kutsujat tunnistetaan Googlen identiteetillä** (`roles/run.invoker`), ei jaetulla tunnisteella. Julkinen pääsy (`allUsers`) on estetty sekä factoryssa että moduulin validoinnissa.
3. **Oletuksena liikenne vain sisäverkosta ja kuormantasaajan kautta.** Tämä sopii yhdyskäytävän taakse.
4. **Agentilla on oma palvelutili**, jolla ei ole muita oikeuksia kuin sen salaisuuksien luku.
5. **Tunnukset Secret Managerista.** Terraform viittaa salaisuuden tunnisteeseen; arvo ei kulje Terraformin eikä tilatiedoston kautta.
6. **Image tiivisteellä.** Cloud Run -käyttöönotto hylkää imagen, jota ei ole kiinnitetty tiivisteellä (`@sha256:`).

### Rekisteri ja portaali

7. **Rekisteri kertoo, mitä on ajossa, ei mitä on suunniteltu.** Merkintä syntyy käyttöönottokuvauksesta, ja sen voi tarkistaa ajossa olevaa agenttia vasten samalla savutestillä. Tila on `verified`, `failed` tai `unverified`.
8. **Avain on agentti ja kohde**, koska sama agentti voi pyöriä useassa paikassa.
9. **Portaali on staattinen HTML-sivu**, joka generoidaan rekisteristä. Ei palvelinta, ei JavaScriptiä, kaikki arvot escapetaan.
10. **Yhdyskäytävää ei rakenneta.** Se on valmista tekniikkaa (Cloudflare Access, pilven API-yhdyskäytävä), kuten idea-dokumentissa todettiin.

### Allekirjoitus ja sisältöluettelo

11. **SBOM CycloneDX 1.5 -muodossa**: Debian- ja Python-paketit imagen sisältä.
12. **Attestaatio on in-toto Statement v1 DSSE-kuoressa, allekirjoitettu Ed25519-avaimella.** Aiheina imagen konfiguraatiotiiviste ja rekisteritiivisteet; sisältönä paketin tiiviste, spec, policy, portin tulos ja SBOM:n tiiviste.
13. **Käyttöönotto voi vaatia attestaation** (`--attestation`, `--public-key`). Silloin allekirjoituksen, paketin ja imagen pitää täsmätä, tai käyttöönottoa ei kirjoiteta. Avaimen tunniste tallentuu käyttöönottokuvaukseen ja rekisteriin.

## Seuraukset

Hyvää:

- Sama image ja sama paketti voidaan viedä paikalliselle palvelimelle ja Cloud Runiin; vain kohdesovitin vaihtuu.
- Portaali näyttää yhdellä silmäyksellä agentin kyvyt, rajaukset, testitulokset, avoimet manuaaliset kontrollit ja sen, vastaako ajossa oleva agentti testattua.
- Väärennetty tai väärälle paketille tehty attestaatio pysäyttää käyttöönoton.
- Formaatit ovat standardeja, joten muut työkalut voivat lukea niitä.

Huonoa:

- **Cloud Run -moduulia ei ole ajettu oikeaa projektia vasten.** Se on validoitu Google-providerin skeemaa vasten (`terraform validate`), mutta `apply` on tekemättä.
- **Avainten hallinta on yksinkertainen**: avainpari tiedostoina. Rekistereissä julkaistaviin allekirjoituksiin Sigstore/cosign on vakiintunut tapa; tämä toteutus kattaa allekirjoituksen ennen rekisteriä ja ilman sitä.
- **SBOM kattaa Debian- ja Python-paketit**, ei esimerkiksi staattisesti linkattuja binäärejä.
- **Rekisterin tila on hetkellinen**: `verified` kertoo, että agentti täsmäsi tarkistushetkellä. Jatkuva valvonta puuttuu.
- **Paikallisen imagen tiiviste ja rekisteritiiviste ovat eri asioita.** Cloud Run -käyttöönoton tiiviste löytyy attestaatiosta vain, jos attestaatio tehtiin pushauksen jälkeen.

## Harkitut vaihtoehdot

- **cosign suoraan.** Lykätty: vaatii ulkoisen työkalun ja yleensä rekisterin. Attestaation muoto on sama, joten siirtyminen on mahdollinen.
- **Portaali palvelimena.** Hylätty toistaiseksi: staattinen sivu riittää, ja sen voi julkaista minkä tahansa yhdyskäytävän takana.
- **Julkinen Cloud Run -palvelu omalla tunnisteella.** Hylätty: alustan oma tunnistautuminen on vahvempi kuin jaettu salaisuus.
