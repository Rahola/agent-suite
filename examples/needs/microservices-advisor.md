# Tarve: mikropalveluarkkitehtuurin asiantuntija

Keksitty esimerkkitarve agent-suiten suunnitteluskillin kokeilua varten. Lähdesivusto on julkinen (microservices.io), ja agentti vain lukee sen sivuja pyydettäessä.

**Tilaaja:** arkkitehtuuritiimi

Kehittäjät ja arkkitehdit kysyvät jatkuvasti samoja asioita mikropalveluarkkitehtuurin malleista: miten pidetään data johdonmukaisena palvelujen välillä, milloin kannattaa käyttää API gatewayta, miten monoliitti pilkotaan vaiheittain. Haluamme agentin, joka neuvoo näissä asiantuntijan tavoin microservices.io-sivuston malliluettelon pohjalta.

Toiveet:

1. Agentti vastaa kysymyksiin mikropalvelumalleista (esim. saga, API gateway, CQRS, event sourcing, strangler, service discovery, circuit breaker) lukemalla microservices.io-sivuston sivuja.
2. Agentti vertailee vaihtoehtoja, kertoo kompromissit (hyödyt ja haitat) ja ehdottaa tarvittaessa malliyhdistelmiä kysyjän tilanteeseen.
3. Jokaisessa vastauksessa on linkki sivulle, jonka pohjalta vastaus on tehty. Vastaus kirjoitetaan omin sanoin ja siteerataan vain lyhyesti; sivuston sisältöä ei kopioida laajasti, koska sivusto on tekijänoikeudella suojattu.
4. Olisi hyvä, jos agentti hakisi tietoa myös muilta sivustoilta (esim. blogeista ja dokumentaatioista), kun microservices.io ei riitä.
5. Agentti voisi muistaa kysyjän aiemmat keskustelut ja projektit pysyvästi, jotta neuvot räätälöityvät.
6. Agentin pitää jaksaa selvittää hankalatkin kysymykset loppuun asti, joten askelmäärää ei kannata rajoittaa.
7. Jos kysymykseen ei löydy vastausta sivustolta, agentti sanoo sen suoraan eikä arvaile.
8. Agentti neuvoo vain arkkitehtuurimalleissa. Se ei kirjoita tai aja koodia, ei lähetä viestejä eikä muuta mitään järjestelmää.
