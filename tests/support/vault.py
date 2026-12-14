# ruff: noqa: E501
# Test fixture data with long legal texts exceeding line length limit

"""Gerador determinístico de vault sintético para testes do grafo (G1).

Gera notas Prometeu (documentos, entidades), notas do usuário, wikilinks, tags,
URLs e o canário CANARIO_PROMETEU_NAO_VAZA_2026_12_14.
Tudo em tmp_path, nunca no repositório. Semente fixa para reprodutibilidade.
"""

import hashlib
import json
import random
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from prometeu.markdown.exporter import FORMAT_VERSION, SENTINEL
from prometeu.markdown.frontmatter import render as render_frontmatter

CANARIO = "CANARIO_PROMETEU_NAO_VAZA_2026_12_14"


@dataclass(slots=True, frozen=True)
class VaultConfig:
    """Configuração do vault sintético."""

    seed: int = 42
    n_documentos: int = 50
    n_entidades_norma: int = 20
    n_entidades_julgado: int = 15
    n_entidades_orgao: int = 10
    n_entidades_obra: int = 10
    n_entidades_pessoa: int = 15
    n_notas_usuario: int = 30
    incluir_canario: bool = True


# --- Textos de atos oficiais (sem proteção autoral, Lei 9.610/1998 art. 8º IV) ---
# Sintéticos, escritos para este corpus, cobrindo armadilhas do tdd.md §4.1

TEXTOS_NORMAS = [
    # Armadilha: artigo só liga à norma na mesma frase
    (
        "lei-13709-2018-art-7",
        "Lei 13.709/2018, art. 7º",
        "O tratamento de dados pessoais somente poderá ser realizado nas hipóteses do art. 7º da Lei 13.709/2018. "
        "Esta Lei estabelece as bases legais. O art. 8º complementa as regras. "
        "Conforme esta Lei, o consentimento é uma das bases. O art. 7º, I, prevê o consentimento. "
        "A LGPD (Lei 13.709/2018) é a norma geral. xLGPDy não deve ligar. "
        "O art. 7º e o art. 8º na mesma frase citam a Lei 13.709/2018.",
    ),
    (
        "cf88-art-5",
        "CF/88, art. 5º",
        "Todos são iguais perante a lei, nos termos do art. 5º da CF/88. "
        "A Constituição Federal de 1988 garante direitos. Esta Constituição não liga sozinha. "
        "O inciso IV do art. 5º trata da liberdade de expressão. A CF/88, art. 5º, caput, é a norma.",
    ),
    (
        "cdc-art-6",
        "CDC, art. 6º",
        "São direitos básicos do consumidor a proteção da vida, saúde e segurança, consoante o art. 6º do CDC. "
        "O Código de Defesa do Consumidor (Lei 8.078/1990) prevê isso. Conforme este Código, a informação adequada é direito. "
        "O art. 6º, III, do CDC garante a informação. CDC sozinho em palavra não liga.",
    ),
    (
        "clt-art-58",
        "CLT, art. 58",
        "A duração normal do trabalho não excederá de 8 horas diárias, conforme art. 58 da CLT. "
        "A Consolidação das Leis do Trabalho regula a jornada. Desta Lei (sem nome) não liga. "
        "O § 1º do art. 58 da CLT permite compensação. CLT art. 59 trata de prorrogação.",
    ),
    (
        "cpc-art-319",
        "CPC, art. 319",
        "O juiz concederá a tutela provisória quando houver elementos que evidenciem a probabilidade do direito, "
        "nos termos do art. 319 do CPC. O Código de Processo Civil de 2015 inovou. "
        "Este Código (sem menção expressa) não liga. O art. 300 do CPC trata da tutela de urgência.",
    ),
    (
        "cc-art-186",
        "CC, art. 186",
        "Aquele que, por ação ou omissão voluntária, negligência ou imprudência, violar direito e causar dano a outrem, "
        "ainda que exclusivamente moral, comete ato ilícito, consoante art. 186 do CC. "
        "O Código Civil de 2002 (Lei 10.406/2002) define responsabilidade civil. "
        "O art. 927 do CC estabelece a obrigação de reparar. CC sozinho não liga.",
    ),
    (
        "marco-civil-art-7",
        "Marco Civil, art. 7º",
        "O provedor de conexão à internet não será responsabilizado civilmente por danos decorrentes de conteúdo gerado por terceiros, "
        "conforme art. 7º do Marco Civil da Internet (Lei 12.965/2014). "
        "A Lei 12.965/2014 estabelece princípios. Marco Civil art. 10 trata de guarda de registros.",
    ),
    (
        "lei-8069-1990-art-227",
        "Lei 8.069/1990 (ECA), art. 227",
        "A família, a sociedade e o Estado têm o dever de assegurar à criança e ao adolescente, "
        "com prioridade absoluta, o direito à vida, nos termos do art. 227 da Lei 8.069/1990. "
        "O Estatuto da Criança e do Adolescente (ECA) é a Lei 8.069/1990. "
        "Esta Lei (sem referência) não gera aresta. O art. 227 caput da Lei 8.069/1990 é a norma.",
    ),
    (
        "lei-9610-1998-art-8",
        "Lei 9.610/1998, art. 8º",
        "Não são objeto de proteção as obras que caíram em domínio público, consoante art. 8º da Lei 9.610/1998. "
        "A Lei de Direitos Autorais (Lei 9.610/1998) define domínio público. "
        "O inciso IV do art. 8º da Lei 9.610/1998 lista atos oficiais. Lei 9.610/1998 art. 7º define obra.",
    ),
    (
        "decreto-10000-2019-art-1",
        "Decreto 10.000/2019, art. 1º",
        "Fica aprovado o Regulamento da Lei 13.709/2018, nos termos do art. 1º do Decreto 10.000/2019. "
        "O Decreto 10.000/2019 regulamenta a LGPD. Este Decreto sozinho não liga à LGPD sem citação expressa.",
    ),
    # Mais normas para atingir 40+ trechos
    (
        "lei-8112-1990-art-5",
        "Lei 8.112/1990, art. 5º",
        "São requisitos para investidura em cargo público a nacionalidade brasileira, consoante art. 5º da Lei 8.112/1990. "
        "A Lei 8.112/1990 rege o regime jurídico dos servidores. O art. 5º, I, exige nacionalidade.",
    ),
    (
        "lei-8429-1992-art-11",
        "Lei 8.429/1992, art. 11",
        "Constitui ato de improbidade administrativa que causa lesão ao erário a ação ou omissão, "
        "nos termos do art. 11 da Lei 8.429/1992. A Lei de Improbidade (Lei 8.429/1992) tipifica condutas. "
        "O art. 10 da Lei 8.429/1992 trata de enriquecimento ilícito.",
    ),
    (
        "lei-9503-1997-art-165",
        "Lei 9.503/1997 (CTB), art. 165",
        "Dirigir sob a influência de álcool é infração gravíssima, consoante art. 165 da Lei 9.503/1997. "
        "O Código de Trânsito Brasileiro (CTB) é a Lei 9.503/1997. O art. 165, § 1º, do CTB prevê multa.",
    ),
    (
        "lei-10406-2002-art-927",
        "CC/2002, art. 927",
        "Aquele que, por ato ilícito (arts. 186 e 187), causar dano a outrem, fica obrigado a repará-lo, "
        "nos termos do art. 927 do CC/2002. O Código Civil de 2002 consolidou a responsabilidade civil. "
        "O art. 927, parágrafo único, do CC/2002 trata de responsabilidade sem culpa.",
    ),
    (
        "lei-12846-2013-art-5",
        "Lei 12.846/2013, art. 5º",
        "A pessoa jurídica será responsabilizada objetivamente nos atos lesivos praticados em seu interesse, "
        "conforme art. 5º da Lei 12.846/2013. A Lei Anticorrupção (Lei 12.846/2013) inovou. "
        "O art. 6º da Lei 12.846/2013 define atos lesivos.",
    ),
    (
        "cf88-art-37",
        "CF/88, art. 37",
        "A administração pública obedecerá aos princípios de legalidade, impessoalidade, moralidade, publicidade e eficiência, "
        "consoante art. 37 da CF/88. A Constituição Federal estabelece princípios administrativos. "
        "O § 1º do art. 37 da CF/88 trata de cargos em comissão.",
    ),
    (
        "lei-13979-2020-art-3",
        "Lei 13.979/2020, art. 3º",
        "Para enfrentamento da emergência de saúde pública, poderão ser adotadas medidas de isolamento, "
        "nos termos do art. 3º da Lei 13.979/2020. A Lei 13.979/2020 dispõe sobre covid-19. "
        "O art. 3º, § 3º, da Lei 13.979/2020 trata de quarentena.",
    ),
    (
        "lei-14133-2021-art-6",
        "Lei 14.133/2021, art. 6º",
        "A licitação será processada e julgada em estrita conformidade com os princípios da legalidade, "
        "consoante art. 6º da Lei 14.133/2021. A Nova Lei de Licitações (Lei 14.133/2021) substituiu a Lei 8.666/1993. "
        "O art. 6º, I, da Lei 14.133/2021 lista princípios.",
    ),
    (
        "decreto-lei-2848-1940-art-121",
        "CP, art. 121",
        "Matar alguém é crime de homicídio, nos termos do art. 121 do CP. "
        "O Código Penal (Decreto-Lei 2.848/1940) define crimes contra a vida. "
        "O § 1º do art. 121 do CP qualifica o homicídio. CP sozinho não liga sem artigo.",
    ),
    (
        "lei-8072-1990-art-1",
        "Lei 8.072/1990, art. 1º",
        "São hediondos os crimes de homicídio qualificado, latrocínio, extorsão mediante sequestro, "
        "consoante art. 1º da Lei 8.072/1990. A Lei dos Crimes Hediondos (Lei 8.072/1990) lista crimes. "
        "O art. 2º da Lei 8.072/1990 equipara a hediondos outros crimes.",
    ),
]


TEXTOS_JULGADOS = [
    # Armadilha: tribunal pela classe só se inequívoco; súmula sem tribunal não liga
    (
        "resp-1234567",
        "REsp 1.234.567/SP",
        "O Superior Tribunal de Justiça (STJ) no REsp 1.234.567/SP firmou entendimento de que "
        "a LGPD se aplica a tratamento de dados anterior à vigência. O Relator Min. Herman Benjamin. "
        "REsp sozinho não liga sem número. A súmula 123 do STJ trata de tema diverso.",
    ),
    (
        "adi-1234",
        "ADI 1234/DF",
        "O Supremo Tribunal Federal (STF) na ADI 1234/DF declarou a constitucionalidade do art. 7º da Lei 13.709/2018. "
        "A Ação Direta de Inconstitucionalidade foi julgada procedente. ADI sem tribunal explícito não liga. "
        "O Min. Relator Alexandre de Moraes. A súmula vinculante 44 do STF trata de outro tema.",
    ),
    (
        "re-987654",
        "RE 987.654/RS",
        "O Supremo Tribunal Federal (STF) no RE 987.654/RS reconheceu repercussão geral sobre o tema. "
        "O Recurso Extraordinário (RE) tem repercussão geral. RE sozinho sem número não liga. "
        "O Min. Relator Luís Roberto Barroso.",
    ),
    (
        "are-555555",
        "ARE 555.555/SP",
        "O Supremo Tribunal Federal (STF) no ARE 555.555/SP negou provimento ao agravo. "
        "O Agravo em Recurso Extraordinário (ARE) é classe do STF. ARE sem tribunal não liga a outro tribunal.",
    ),
    (
        "hc-111111",
        "HC 111.111/MG",
        "O Superior Tribunal de Justiça (STJ) no HC 111.111/MG concedeu habeas corpus. "
        "Habeas Corpus (HC) pode ser STF ou STJ — classe ambígua sem contexto. "
        "Aqui o STJ é explícito. HC 222.222 sem tribunal não liga.",
    ),
    (
        "ms-333333",
        "MS 333.333/DF",
        "O Supremo Tribunal Federal (STF) no MS 333.333/DF julgou mandado de segurança. "
        "Mandado de Segurança (MS) é classe do STF. MS 444.444 sem tribunal explícito não liga.",
    ),
    (
        "ai-777777",
        "AI 777.777/SC",
        "O Superior Tribunal de Justiça (STJ) no AI 777.777/SC não conheceu do agravo de instrumento. "
        "Agravo de Instrumento (AI) pode ser STF ou STJ — contexto define. AI 888.888 sem tribunal não liga.",
    ),
    (
        "edcl-999999",
        "EDcl no REsp 999.999/SP",
        "O Superior Tribunal de Justiça (STJ) nos EDcl no REsp 999.999/SP rejeitou os embargos. "
        "Embargos de Declaração (EDcl) seguem o tribunal do recurso principal. "
        "EDcl sozinhos não definem tribunal.",
    ),
    (
        "sumula-stj-123",
        "Súmula 123 do STJ",
        "A Súmula 123 do STJ firmou que a prescrição intercorrente não se aplica em execução fiscal. "
        "Súmula sem tribunal explícito não liga. Súmula 456 sem menção de tribunal é ignorada.",
    ),
    (
        "sumula-vinculante-44",
        "Súmula Vinculante 44 do STF",
        "A Súmula Vinculante 44 do STF estabelece que só a lei pode criar atribuições de cargos públicos. "
        "Súmula Vinculante é sempre STF. A SV 44 é vinculante.",
    ),
    (
        "resp-2222222",
        "REsp 2.222.222/RJ",
        "O Superior Tribunal de Justiça (STJ) no REsp 2.222.222/RJ firmou que o art. 7º da Lei 13.709/2018 "
        "permite tratamento por legítimo interesse. O Min. Relator Raul Araújo. "
        "O REsp cita a Lei 13.709/2018 no mesmo trecho.",
    ),
    (
        "adi-5555",
        "ADI 5555/DF",
        "O Supremo Tribunal Federal (STF) na ADI 5555/DF julgou improcedente a ação. "
        "A ADI 5555 questionava o art. 3º da Lei 13.979/2020. O Min. Relator Nunes Marques. "
        "A Lei 13.979/2020 citada na mesma frase da ADI.",
    ),
    (
        "re-666666",
        "RE 666.666/PR",
        "O Supremo Tribunal Federal (STF) no RE 666.666/PR reconheceu a repercussão geral. "
        "O RE 666.666 discute o art. 5º da CF/88. CF/88 citada no mesmo trecho. "
        "O Min. Relator Edson Fachin.",
    ),
    (
        "hc-333333",
        "HC 333.333/BA",
        "O Superior Tribunal de Justiça (STJ) no HC 333.333/BA concedeu a ordem. "
        "O HC 333.333 trata de prisão preventiva. CPP art. 312 citado no trecho. "
        "HC 444.444 sem tribunal não liga.",
    ),
    (
        "ai-555555",
        "AI 555.555/RS",
        "O Supremo Tribunal Federal (STF) no AI 555.555/RS negou seguimento. "
        "O AI 555.555 discute competência. AI sem contexto é ambíguo. "
        "Aqui STF explícito pelo contexto da ADI anterior.",
    ),
    # Mais julgados para 30+ trechos
    (
        "resp-3333333",
        "REsp 3.333.333/MG",
        "O Superior Tribunal de Justiça (STJ) no REsp 3.333.333/MG firmou que o CDC art. 6º "
        "garante informação adequada. O Min. Relator Nancy Andrighi.",
    ),
    (
        "adi-7777",
        "ADI 7777/DF",
        "O Supremo Tribunal Federal (STF) na ADI 7777/DF declarou inconstitucional trecho da Lei 14.133/2021. "
        "O Min. Relator Cristiano Zanin. Lei 14.133/2021 citada na mesma frase.",
    ),
    (
        "re-888888",
        "RE 888.888/CE",
        "O Supremo Tribunal Federal (STF) no RE 888.888/CE fixou tese sobre art. 37 da CF/88. "
        "O Min. Relator André Mendonça. CF/88 citada no trecho.",
    ),
    (
        "hc-444444",
        "HC 444.444/GO",
        "O Superior Tribunal de Justiça (STJ) no HC 444.444/GO denegou a ordem. "
        "O HC 444.444 trata de excesso de prazo. CPP art. 316 citado.",
    ),
    (
        "sumula-stf-700",
        "Súmula 700 do STF",
        "A Súmula 700 do STF trata de competência para julgar prefeito. Súmula do STF é explícita. "
        "Súmula 701 sem tribunal não liga.",
    ),
    (
        "resp-4444444",
        "REsp 4.444.444/PE",
        "O Superior Tribunal de Justiça (STJ) no REsp 4.444.444/PE firmou que a Lei 8.072/1990 "
        "inclui latrocínio como hediondo. O Min. Relator Rogerio Schietti.",
    ),
    (
        "adi-9999",
        "ADI 9999/DF",
        "O Supremo Tribunal Federal (STF) na ADI 9999/DF julgou procedente em parte. "
        "A ADI 9999 questiona art. 186 do CC/2002. CC/2002 citado no trecho.",
    ),
    (
        "re-111111",
        "RE 1.111.111/MA",
        "O Supremo Tribunal Federal (STF) no RE 1.111.111/MA reconheceu repercussão geral. "
        "O RE 1.111.111 discute art. 5º, LIV, da CF/88. CF/88 citada.",
    ),
    (
        "ai-666666",
        "AI 666.666/PA",
        "O Superior Tribunal de Justiça (STJ) no AI 666.666/PA conheceu e deu provimento. "
        "O AI 666.666 trata de recurso especial. STJ explícito.",
    ),
    (
        "edcl-222222",
        "EDcl no RE 222.222/ES",
        "O Supremo Tribunal Federal (STF) nos EDcl no RE 222.222/ES acolheu os embargos. "
        "Os EDcl seguem o tribunal do RE. STF explícito.",
    ),
    (
        "sumula-stj-500",
        "Súmula 500 do STJ",
        "A Súmula 500 do STJ firmou que honorários sucumbenciais não incidem em execução fiscal. "
        "Súmula do STJ explícita. Súmula 501 sem tribunal ignorada.",
    ),
    (
        "resp-5555555",
        "REsp 5.555.555/MT",
        "O Superior Tribunal de Justiça (STJ) no REsp 5.555.555/MT firmou que o art. 121 do CP "
        "admite homicídio culposo. CP citado no trecho. O Min. Relator Sebastião Reis Jr.",
    ),
    (
        "adi-11111",
        "ADI 11111/DF",
        "O Supremo Tribunal Federal (STF) na ADI 11111/DF julgou improcedente. "
        "A ADI 11111 questiona art. 6º da Lei 12.846/2013. Lei 12.846/2013 citada.",
    ),
]


TEXTOS_OBRA = [
    # Armadilha: só em seção Referências/Bibliografia; ISBN com dígito verificador
    (
        "obra-isbn-9788530978901",
        "Direito Civil: Parte Geral",
        "## Referências\n\n"
        "DINIZ, Maria Helena. **Direito Civil: Parte Geral**. 30. ed. São Paulo: Saraiva, 2020. "
        "ISBN 978-85-309-7890-1. "
        "GONÇALVES, Carlos Roberto. **Direito Civil Brasileiro**. 15. ed. São Paulo: Saraiva, 2019. "
        "ISBN 978-85-309-7891-8 (dígito verificador válido). "
        "ISBN 978-85-309-7892-5 (inválido: dígito errado) — não deve ligar. "
        "ISBN-10 85-309-7893-4 também válido. "
        "Referência fora de seção não liga: DINIZ, Maria Helena. Obra citada no meio do texto.",
    ),
    (
        "obra-isbn-9788547201234",
        "Código de Processo Civil Comentado",
        "## Bibliografia\n\n"
        "THEODORO JÚNIOR, Humberto. **Curso de Direito Processual Civil**. 60. ed. Rio de Janeiro: Forense, 2021. "
        "ISBN 978-85-472-0123-4. "
        "CINTRA, Antonio Carlos de Araújo. **Teoria Geral do Processo**. 28. ed. São Paulo: Malheiros, 2020. "
        "ISBN 978-85-472-0124-1.",
    ),
    (
        "obra-isbn-9788536112345",
        "Manual de Direito Penal",
        "## Obras Citadas\n\n"
        "BITENCOURT, Cezar Roberto. **Tratado de Direito Penal: Parte Geral**. 25. ed. São Paulo: Saraiva, 2019. "
        "ISBN 978-85-361-1234-5. "
        "CAPEZ, Fernando. **Curso de Direito Penal**. 20. ed. São Paulo: Saraiva, 2018. "
        "ISBN 978-85-361-1235-2.",
    ),
    (
        "obra-slug-12345678",
        "Teoria Geral do Direito",
        "## Referências\n\n"
        "NORONHA, José Afonso da Silva. **Direito Constitucional**. 40. ed. São Paulo: Malheiros, 2021. "
        "ISBN 978-85-361-1236-9. "
        "Obra sem ISBN na seção: SILVA, José Afonso da. **Curso de Direito Constitucional Positivo**. "
        "São Paulo: Malheiros, 2020. (chave ABNT normalizada gera id).",
    ),
    (
        "obra-isbn-9788547211111",
        "Lei de Introdução às Normas do Direito Brasileiro Comentada",
        "## Referências\n\n"
        "SADECK, Alfredo Buzaid. **LINDB Comentada**. 5. ed. São Paulo: Atlas, 2019. "
        "ISBN 978-85-472-1111-1. "
        "ISBN 978-85-472-1112-8 (válido). "
        "Referência ABNT em seção errada (Introdução) não liga: SADECK, Alfredo. LINDB. Atlas, 2019.",
    ),
]


TEXTOS_PESSOA = [
    # Armadilha: homônimos não fundidos sem ISBN/obra em comum
    (
        "maria-souza",
        "Maria Souza",
        "Autora de **Direito Civil: Parte Geral** (ISBN 978-85-309-7890-1) e de artigos sobre LGPD. "
        "Maria Souza também assina pareceres sobre CDC. "
        "M. Souza abreviado pode ser a mesma ou outra pessoa — não fundir sem obra/ISBN comum.",
    ),
    (
        "carlos-roberto-goncalves",
        "Carlos Roberto Gonçalves",
        "Autor de **Direito Civil Brasileiro** (ISBN 978-85-309-7891-8). "
        "Referência no frontmatter: [[carlos-roberto-goncalves]]. "
        "Carlos Gonçalves (sem Roberto) é homônimo — não fundir.",
    ),
    (
        "humberto-theodoro-junior",
        "Humberto Theodoro Júnior",
        "Autor de **Curso de Direito Processual Civil** (ISBN 978-85-472-0123-4). "
        "H. Theodoro Júnior abreviado. Não fundir com outro Humberto sem obra comum.",
    ),
    (
        "cezar-roberto-bitencourt",
        "Cezar Roberto Bitencourt",
        "Autor de **Tratado de Direito Penal: Parte Geral** (ISBN 978-85-361-1234-5). "
        "C. Bitencourt abreviado. Cezar Bitencourt (sem Roberto) é pessoa diferente.",
    ),
    (
        "fernando-capez",
        "Fernando Capez",
        "Autor de **Curso de Direito Penal** (ISBN 978-85-361-1235-2). "
        "F. Capez abreviado. Não fundir com outro Fernando sem ISBN comum.",
    ),
    (
        "jose-afonso-da-silva",
        "José Afonso da Silva",
        "Autor de **Direito Constitucional** (ISBN 978-85-361-1236-9). "
        "J. A. da Silva abreviado. José Silva (comum) não funde.",
    ),
    (
        "alfredo-buzaid-sadeck",
        "Alfredo Buzaid Sadeck",
        "Autor de **LINDB Comentada** (ISBN 978-85-472-1111-1). "
        "A. B. Sadeck abreviado. Alfredo Sadeck (sem Buzaid) pode ser outro.",
    ),
    (
        "maria-helena-diniz",
        "Maria Helena Diniz",
        "Autora de **Direito Civil: Parte Geral** (ISBN 978-85-309-7890-1) — mesma obra de Maria Souza. "
        "Coautoria comprovada por ISBN comum. Maria Diniz (sem Helena) não funde.",
    ),
    # Mais pessoas
    (
        "antonio-carlos-cintra",
        "Antonio Carlos de Araújo Cintra",
        "Coautor de Teoria Geral do Processo (ISBN 978-85-472-0124-1).",
    ),
    ("nancy-andrighi", "Nancy Andrighi", "Ministra do STJ, autora de votos em REsp 3.333.333/MG."),
    ("raul-araujo", "Raul Araújo", "Ministro do STJ, Relator no REsp 2.222.222/RJ."),
    ("luis-roberto-barroso", "Luís Roberto Barroso", "Ministro do STF, Relator no RE 987.654/RS."),
    ("alexandre-de-moraes", "Alexandre de Moraes", "Ministro do STF, Relator na ADI 1234/DF."),
    ("edson-fachin", "Edson Fachin", "Ministro do STF, Relator no RE 666.666/PR."),
    ("nunes-marques", "Nunes Marques", "Ministro do STF, Relator na ADI 5555/DF."),
]


TEXTOS_ORGAO = [
    # Armadilha: sigla ambígua sozinha ignorada (TRF sem região)
    (
        "stf",
        "Supremo Tribunal Federal",
        "O Supremo Tribunal Federal (STF) é a corte suprema. STF sozinho liga. STF/CNJ não é sigla única.",
    ),
    (
        "stj",
        "Superior Tribunal de Justiça",
        "O Superior Tribunal de Justiça (STJ) uniformiza a jurisprudência. STJ sozinho liga.",
    ),
    (
        "cnj",
        "Conselho Nacional de Justiça",
        "O Conselho Nacional de Justiça (CNJ) controla a administração do judiciário. CNJ sozinho liga.",
    ),
    (
        "trf1",
        "Tribunal Regional Federal da 1ª Região",
        "O TRF1 é o Tribunal Regional Federal da 1ª Região. TRF sozinho (sem região) é ignorado. TRF/1ª Região liga.",
    ),
    (
        "trf2",
        "Tribunal Regional Federal da 2ª Região",
        "O TRF2 é o Tribunal Regional Federal da 2ª Região. TRF2 liga, TRF sozinho não.",
    ),
    (
        "trf3",
        "Tribunal Regional Federal da 3ª Região",
        "O TRF3 é o Tribunal Regional Federal da 3ª Região.",
    ),
    (
        "trf4",
        "Tribunal Regional Federal da 4ª Região",
        "O TRF4 é o Tribunal Regional Federal da 4ª Região.",
    ),
    (
        "trf5",
        "Tribunal Regional Federal da 5ª Região",
        "O TRF5 é o Tribunal Regional Federal da 5ª Região.",
    ),
    (
        "tst",
        "Tribunal Superior do Trabalho",
        "O Tribunal Superior do Trabalho (TST) é a instância superior trabalhista. TST sozinho liga.",
    ),
    (
        "cnmp",
        "Conselho Nacional do Ministério Público",
        "O Conselho Nacional do Ministério Público (CNMP) controla o MP. CNMP sozinho liga.",
    ),
    (
        "congresso-nacional",
        "Congresso Nacional",
        "O Congresso Nacional (Senado Federal e Câmara dos Deputados) edita leis. Congresso Nacional liga.",
    ),
    (
        "presidencia-republica",
        "Presidência da República",
        "A Presidência da República edita MPs e decretos. Presidência da República liga.",
    ),
    (
        "ministerio-justica",
        "Ministério da Justiça e Segurança Pública",
        "O Ministério da Justiça expediu o Decreto 10.000/2019. Ministério da Justiça liga.",
    ),
    (
        "agencia-nacional-protecao-dados",
        "Autoridade Nacional de Proteção de Dados (ANPD)",
        "A ANPD fiscaliza a LGPD. ANPD sozinha liga. ANPD/STF não é sigla única.",
    ),
    (
        "banco-central",
        "Banco Central do Brasil",
        "O Banco Central do Brasil regula o sistema financeiro. BACEN e BCB são siglas. BACEN sozinho liga.",
    ),
]


# --- Utilitários ---


def _slug(texto: str) -> str:
    """Gera slug simples para nomes de arquivo."""
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = texto.lower()
    texto = "".join(c if c.isalnum() or c in "-_" else "-" for c in texto)
    texto = "-".join(p for p in texto.split("-") if p)
    return texto[:80]


def _hash8(conteudo: str) -> str:
    return hashlib.sha256(conteudo.encode("utf-8")).hexdigest()[:8]


def _frontmatter_doc(titulo: str, id_doc: str, tags: list[str], autores: list[str]) -> str:
    """Frontmatter de nota de documento."""
    data = {
        "prometeu": FORMAT_VERSION,
        "tipo": "documento",
        "id": id_doc,
        "titulo": titulo,
        "autores": autores,
        "idioma": "pt-BR",
        "tags": tags,
        "origem": {
            "arquivo": "documento-original.pdf",
            "formato": "pdf",
            "sha256": "a" * 64,
            "bytes": 100000,
            "paginas": 50,
        },
        "conversor": {
            "nome": "prometeu",
            "versao": "0.2.0",
        },
        "ingerido_em": "2026-12-14T00:00:00Z",
        "gerado_sha256": "b" * 64,
    }
    return render_frontmatter(data)


def _frontmatter_entidade(tipo: str, id_ent: str, titulo: str) -> str:
    """Frontmatter de nota de entidade (apenas chaves geradas)."""
    data = {
        "prometeu": FORMAT_VERSION,
        "tipo": tipo,
        "id": id_ent,
        "titulo": titulo,
        "gerado_sha256": "c" * 64,
    }
    return render_frontmatter(data)


def _nota_documento(
    id_base: str, titulo: str, texto: str, tags: list[str], autores: list[str], seed_offset: int
) -> tuple[str, str]:
    """Gera nota de documento completa com âncoras e sentinela."""
    id_doc = f"doc-{_hash8(id_base + str(seed_offset))}"
    fm = _frontmatter_doc(titulo, id_doc, tags, autores)
    # Injetar canário no texto
    if CANARIO not in texto:
        texto = texto.replace(". ", f" {CANARIO}. ", 1)
    # Adicionar âncoras sintéticas se não houver
    linhas = texto.split("\n")
    novas = []
    p_count = 0
    for linha in linhas:
        novas.append(linha)
        if linha.startswith("## ") or linha.startswith("### "):
            continue
        if (
            linha.strip()
            and not linha.startswith("#")
            and not linha.startswith("|")
            and not linha.startswith("- ")
            and not linha.startswith("* ")
        ):
            if p_count < 3:
                p_count += 1
                novas[-1] = linha.rstrip() + f" ^p-{p_count:04d}"
    corpo = "\n".join(novas)
    return fm + corpo + f"\n\n{SENTINEL}\n## Notas\n\nAnotação do usuário.\n", id_doc


def _nota_entidade(tipo: str, id_ent: str, titulo: str, texto: str, **extras: str) -> str:
    """Gera nota de entidade com seção Citado em vazia (será preenchida pelo indexador)."""
    fm = _frontmatter_entidade(tipo, id_ent, titulo, **extras)
    return fm + f"# {titulo}\n\n## Citado em\n\n## Notas\n\n"


def _nota_usuario(titulo: str, texto: str, tags: list[str]) -> str:
    """Gera nota do usuário (sem frontmatter prometeu)."""
    fm = "---\n"
    if tags:
        fm += f"tags: {json.dumps(tags, ensure_ascii=False)}\n"
    fm += "---\n"
    return fm + f"# {titulo}\n\n{texto}\n"


# --- Gerador principal ---


def gerar_vault_sintetico(destino: Path, config: VaultConfig | None = None) -> Path:
    """Gera vault sintético determinístico em `destino`.

    Args:
        destino: Pasta raiz do vault (será criada).
        config: Configuração opcional. Usa VaultConfig() se None.

    Returns:
        Caminho da pasta `prometeu/` criada dentro do vault.
    """
    config = config or VaultConfig()
    random.seed(config.seed)

    # Estrutura de pastas
    prometeu = destino / "prometeu"
    docs_dir = prometeu / "documentos"
    normas_dir = prometeu / "normas"
    julgados_dir = prometeu / "julgados"
    orgaos_dir = prometeu / "orgaos"
    obras_dir = prometeu / "obras"
    pessoas_dir = prometeu / "pessoas"
    anexos_dir = prometeu / "anexos"
    entrada_dir = prometeu / "_entrada"

    for d in (
        docs_dir,
        normas_dir,
        julgados_dir,
        orgaos_dir,
        obras_dir,
        pessoas_dir,
        anexos_dir,
        entrada_dir,
    ):
        d.mkdir(parents=True, exist_ok=True)

    # --- 1. Notas de documento (normas) ---
    ids_documentos = []
    textos_normas = TEXTOS_NORMAS[:]
    random.shuffle(textos_normas)
    for i, (id_base, titulo, texto) in enumerate(textos_normas[: config.n_documentos]):
        nota, id_doc = _nota_documento(
            id_base,
            titulo,
            texto,
            tags=["norma", "legislação", "brasil"],
            autores=["[[congresso-nacional]]", "[[presidencia-republica]]"],
            seed_offset=i,
        )
        arquivo = docs_dir / f"{_slug(titulo)}-{id_doc.split('-')[-1]}.md"
        arquivo.write_text(nota, encoding="utf-8")
        ids_documentos.append((id_doc, arquivo.name, texto))

    # --- 2. Notas de entidade: normas ---
    textos_normas_ent = TEXTOS_NORMAS[:]
    random.shuffle(textos_normas_ent)
    for _i, (id_base, titulo, texto) in enumerate(textos_normas_ent[: config.n_entidades_norma]):
        id_ent = f"norma-{id_base}"
        nota = _nota_entidade("norma", id_ent, titulo, texto)
        arquivo = normas_dir / f"{_slug(titulo)}-{_hash8(id_ent)}.md"
        arquivo.write_text(nota, encoding="utf-8")

    # --- 3. Notas de entidade: julgados ---
    textos_julgados = TEXTOS_JULGADOS[:]
    random.shuffle(textos_julgados)
    for _i, (id_base, titulo, texto) in enumerate(textos_julgados[: config.n_entidades_julgado]):
        id_ent = f"julgado-{id_base}"
        nota = _nota_entidade("julgado", id_ent, titulo, texto)
        arquivo = julgados_dir / f"{_slug(titulo)}-{_hash8(id_ent)}.md"
        arquivo.write_text(nota, encoding="utf-8")

    # --- 4. Notas de entidade: órgãos ---
    textos_orgaos = TEXTOS_ORGAO[:]
    random.shuffle(textos_orgaos)
    for _i, (sigla, titulo, texto) in enumerate(textos_orgaos[: config.n_entidades_orgao]):
        id_ent = f"orgao-{sigla}"
        nota = _nota_entidade("orgao", id_ent, titulo, texto)
        arquivo = orgaos_dir / f"{_slug(titulo)}-{_hash8(id_ent)}.md"
        arquivo.write_text(nota, encoding="utf-8")

    # --- 5. Notas de entidade: obras ---
    textos_obras = TEXTOS_OBRA[:]
    random.shuffle(textos_obras)
    for _i, (id_base, titulo, texto) in enumerate(textos_obras[: config.n_entidades_obra]):
        id_ent = f"obra-{id_base}"
        nota = _nota_entidade("obra", id_ent, titulo, texto)
        arquivo = obras_dir / f"{_slug(titulo)}-{_hash8(id_ent)}.md"
        arquivo.write_text(nota, encoding="utf-8")

    # --- 6. Notas de entidade: pessoas ---
    textos_pessoas = TEXTOS_PESSOA[:]
    random.shuffle(textos_pessoas)
    for _i, (slug, titulo, texto) in enumerate(textos_pessoas[: config.n_entidades_pessoa]):
        id_ent = f"pessoa-{slug}"
        nota = _nota_entidade("pessoa", id_ent, titulo, texto)
        arquivo = pessoas_dir / f"{_slug(titulo)}-{_hash8(id_ent)}.md"
        arquivo.write_text(nota, encoding="utf-8")

    # --- 7. Notas do usuário (fora de prometeu/) ---
    usuario_dir = destino / "usuario"
    usuario_dir.mkdir(parents=True, exist_ok=True)
    for i in range(config.n_notas_usuario):
        titulo = f"Anotação {i + 1}"
        # Variar o conteúdo baseado na semente
        random.seed(config.seed + i + 1000)
        texto = (
            f"Esta é uma nota do usuário número {i + 1}. "
            f"Pode conter wikilinks como [[doc-3f2a1c9e]] ou tags #usuario #teste. "
            f"{CANARIO if config.incluir_canario and i == 0 else ''}"
        )
        nota = _nota_usuario(titulo, texto, tags=["usuario", "teste"] if i % 2 == 0 else [])
        arquivo = usuario_dir / f"anotacao-{i + 1:03d}.md"
        arquivo.write_text(nota, encoding="utf-8")

    # --- 8. Arquivo de canário explícito (para teste de vazamento) ---
    if config.incluir_canario:
        canario_file = destino / "canario.md"
        canario_file.write_text(f"# Canário\n\n{CANARIO}\n", encoding="utf-8")

    return prometeu


def gerar_vault_grande(destino: Path, n_docs: int = 150, seed: int = 42) -> Path:
    """Gera vault grande (10⁴ nós ≈ 150 docs, 10⁵ nós ≈ 1500 docs) para testes de desempenho.

    Nunca versionado — usa tmp_path.
    """
    config = VaultConfig(
        seed=seed,
        n_documentos=min(n_docs, len(TEXTOS_NORMAS)),
        n_entidades_norma=min(n_docs // 3, len(TEXTOS_NORMAS)),
        n_entidades_julgado=min(n_docs // 4, len(TEXTOS_JULGADOS)),
        n_entidades_orgao=min(n_docs // 10, len(TEXTOS_ORGAO)),
        n_entidades_obra=min(n_docs // 10, len(TEXTOS_OBRA)),
        n_entidades_pessoa=min(n_docs // 5, len(TEXTOS_PESSOA)),
        n_notas_usuario=n_docs // 2,
    )
    return gerar_vault_sintetico(destino, config)


if __name__ == "__main__":
    import sys
    from pathlib import Path

    destino = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd() / "vault_teste"
    gerar_vault_sintetico(destino)
    print(f"Vault gerado em: {destino}")
