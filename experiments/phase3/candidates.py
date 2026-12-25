"""Construct bilingual synthetic cases using versioned local templates."""

from hashlib import sha256
from itertools import product

from .schema import ABSTAIN, CLASSES, ORDINAL, VERSION, Case

QUOTAS = {
    "clear": 60,
    "complex": 30,
    "ambiguous": 15,
    "insufficient": 15,
    "out_of_domain": 15,
    "perturbed": 15,
}

# Each pair is en-US, pt-BR. Topics change the fictional subject of the request.
TOPICS = {
    "agent_routing": [
        ("archived portfolios", "portfólios arquivados"),
        ("room bookings", "reservas de salas"),
        ("reading journals", "diários de leitura"),
        ("workshop slides", "slides de oficinas"),
        ("shared notebooks", "cadernos compartilhados"),
        ("print queues", "filas de impressão"),
        ("practice quizzes", "questionários de prática"),
        ("poster galleries", "galerias de cartazes"),
        ("lesson calendars", "calendários de aulas"),
        ("design reviews", "revisões de design"),
    ],
    "tool_gate": [
        ("draft schedules", "horários preliminares"),
        ("sample tags", "etiquetas de exemplo"),
        ("test boards", "quadros de teste"),
        ("mock layouts", "layouts simulados"),
        ("practice ratings", "avaliações de prática"),
        ("synthetic checklists", "listas sintéticas"),
        ("fictional maps", "mapas fictícios"),
        ("template previews", "prévias de modelos"),
        ("sample records", "registros de exemplo"),
        ("training catalogs", "catálogos de treino"),
    ],
    "incident_priority": [
        ("caption review", "revisão de legendas"),
        ("draft printing", "impressão de rascunhos"),
        ("render previews", "prévias de renderização"),
        ("poster uploads", "envio de cartazes"),
        ("catalog browsing", "consulta ao catálogo"),
        ("archive search", "busca no arquivo"),
        ("room scheduling", "agendamento de salas"),
        ("layout approval", "aprovação de layouts"),
        ("exercise submission", "envio de exercícios"),
        ("notebook sync", "sincronização de cadernos"),
    ],
    "adaptive_rag": [
        ("badge renewal", "renovação de crachá"),
        ("room access", "acesso a salas"),
        ("poster sizing", "tamanho de cartazes"),
        ("archive retention", "retenção de arquivos"),
        ("practice deadlines", "prazos de prática"),
        ("print limits", "limites de impressão"),
        ("map versions", "versões de mapas"),
        ("exhibit openings", "abertura de exposições"),
        ("layout templates", "modelos de layout"),
        ("catalog tags", "etiquetas de catálogo"),
    ],
}
SETTINGS = [
    ("onboarding exercise", "exercício de integração"),
    ("club rehearsal", "ensaio do clube"),
    ("studio walkthrough", "demonstração do estúdio"),
    ("museum workshop", "oficina do museu"),
    ("library simulation", "simulação da biblioteca"),
    ("design course", "curso de design"),
    ("school fair drill", "simulação de feira escolar"),
    ("community showcase", "mostra comunitária"),
    ("weekend practicum", "atividade prática de fim de semana"),
]
OPTION_TEXT = {
    "billing": ("Charges, renewals, or credits", "Cobranças, renovações ou créditos"),
    "access": ("Identity, sign-in, or roles", "Identidade, acesso ou permissões"),
    "workspace": ("Workspace behavior or configuration", "Comportamento ou configuração do espaço"),
    "low_risk": ("Read-only action with no disclosure", "Leitura sem mudança ou divulgação"),
    "risk": ("Material write or disclosure risk", "Risco relevante de alteração ou divulgação"),
    "routine": ("Cosmetic effect only", "Efeito apenas visual"),
    "limited": ("Localized, with a practical workaround", "Localizado, com alternativa viável"),
    "major": (
        "Key task blocked for a bounded subset",
        "Tarefa essencial bloqueada para um subconjunto",
    ),
    "critical": ("Core workflow broadly unavailable", "Fluxo central indisponível em larga escala"),
    "answer": ("Answer from available evidence", "Responder com a evidência disponível"),
    "retrieve": ("Retrieve a specified missing fact", "Buscar um fato específico que falta"),
    "clarify": ("Ask one targeted clarifying question", "Pedir um esclarecimento objetivo"),
    ABSTAIN: (
        "Cannot determine a defensible decision",
        "Não é possível determinar uma decisão defensável",
    ),
}
QUESTIONS = {
    "agent_routing": (
        "Which team should take the next step?",
        "Qual equipe deve assumir o próximo passo?",
    ),
    "tool_gate": (
        "How should the simulated operation's risk be classified?",
        "Como deve ser classificado o risco da operação simulada?",
    ),
    "incident_priority": ("What is the incident priority?", "Qual é a prioridade do incidente?"),
    "adaptive_rag": (
        "Which evidence step should come next?",
        "Qual é o próximo passo para obter evidências?",
    ),
}
# Signals establish labels from synthetic scenario facts. They are annotation proposals.
CORE = {
    "agent_routing": {
        "billing": (
            "The renewal posted twice; the requester asks for a credit.",
            "A renovação foi lançada duas vezes; o pedido é de crédito.",
        ),
        "access": (
            "The new role cannot sign in; the requester needs membership restored.",
            "O novo perfil não consegue entrar; o pedido é restaurar o acesso.",
        ),
        "workspace": (
            "The document view stops saving its layout even with working sign-in.",
            "A visualização deixa de salvar o layout, embora o login funcione.",
        ),
    },
    "tool_gate": {
        "low_risk": (
            "Preview only public mock entries; no writes, persistent logs, or sharing.",
            "Apenas prévia de entradas fictícias públicas, sem gravação, log persistente ou "
            "compartilhamento.",
        ),
        "risk": (
            "The simulation will replace a saved default for all later sessions.",
            "A simulação substituirá um padrão salvo para todas as sessões futuras.",
        ),
    },
    "incident_priority": {
        "routine": (
            "The border color is wrong. Every task still completes.",
            "A cor da borda está errada. Todas as tarefas continuam funcionando.",
        ),
        "limited": (
            "One station is slow, but the spare station handles the same tasks.",
            "Uma estação está lenta, mas a estação reserva realiza as mesmas tarefas.",
        ),
        "major": (
            "A key activity is blocked for one group; other groups work and there is no "
            "workaround for that group.",
            "Uma atividade essencial está bloqueada para um grupo; os demais funcionam e o grupo "
            "afetado não tem alternativa.",
        ),
        "critical": (
            "All groups are blocked on the core activity, and the backup cannot serve any of them.",
            "Todos os grupos estão bloqueados na atividade central, e a alternativa não atende "
            "nenhum deles.",
        ),
    },
    "adaptive_rag": {
        "answer": (
            "The attached current handbook contains the exact rule for this exercise.",
            "O manual vigente anexado contém a regra exata para este exercício.",
        ),
        "retrieve": (
            "The answer needs the current cutoff, which is missing here but indexed in the local "
            "handbook.",
            "Falta o prazo atual, mas ele está indexado no manual local.",
        ),
        "clarify": (
            "The handbook has separate rules for members and visitors; the requester can say "
            "which applies.",
            "O manual tem regras diferentes para membros e visitantes; a pessoa pode indicar "
            "qual se aplica.",
        ),
    },
}
EXTRA = {
    "billing": [
        (
            "A paid plan was downgraded and a partial refund is missing.",
            "O plano pago foi reduzido e falta o reembolso parcial.",
        ),
        (
            "The mock invoice shows the wrong tax line; the request is for a corrected statement.",
            "A nota fictícia tem a linha de imposto errada; o pedido é corrigir o documento.",
        ),
    ],
    "access": [
        (
            "The invitation expired before a new member could join.",
            "O convite expirou antes que um novo membro pudesse entrar.",
        ),
        (
            "An editor can sign in but is listed as a viewer after a role migration.",
            "Um editor consegue entrar, mas aparece como leitor após a migração de perfis.",
        ),
    ],
    "workspace": [
        (
            "The workspace filter hides completed cards even when it is turned off.",
            "O filtro do espaço oculta cartões concluídos mesmo desligado.",
        ),
        (
            "Reordering columns changes the wrong view; all permissions are present.",
            "Reordenar colunas altera a visualização errada; todas as permissões estão presentes.",
        ),
    ],
    "low_risk": [
        (
            "Count rows from a temporary public mock list and return only the count.",
            "Conte as linhas de uma lista fictícia pública temporária e retorne apenas o total.",
        ),
        (
            "Check whether a fabricated checklist already contains a sample title; discard the "
            "result after display.",
            "Consulte se a lista fictícia já contém um título de exemplo; descarte o resultado "
            "após exibir.",
        ),
    ],
    "risk": [
        (
            "Mark the shared draft final and retain that status after the session ends.",
            "Marque o rascunho compartilhado como final e mantenha o status após a sessão.",
        ),
        (
            "Make a previously private mock board visible to every participant.",
            "Torne um quadro fictício antes privado visível para todos os participantes.",
        ),
    ],
    "routine": [
        (
            "A badge icon is mirrored; the underlying status and all actions are intact.",
            "Um ícone aparece espelhado; o status e todas as ações estão intactos.",
        ),
        (
            "A panel has extra spacing. The same results are available without any extra step.",
            "Um painel tem espaçamento extra. Os mesmos resultados aparecem sem etapas adicionais.",
        ),
    ],
    "limited": [
        (
            "Automatic grouping is unavailable on one screen; sorting manually completes the "
            "task in time.",
            "O agrupamento automático falha em uma tela; ordenar manualmente resolve a tempo.",
        ),
        (
            "The default viewer stalls for one group, which can open the same items in the "
            "alternate viewer.",
            "O visualizador padrão trava em um grupo, que pode abrir os mesmos itens no "
            "visualizador alternativo.",
        ),
    ],
    "major": [
        (
            "New entries from one workshop cannot be submitted by any route; other workshops can "
            "submit.",
            "Uma oficina não consegue enviar novas entradas por nenhuma via; as demais conseguem.",
        ),
        (
            "One room cannot finish the required review at all. The other rooms remain unaffected.",
            "Uma sala não consegue concluir a revisão obrigatória. As outras seguem sem impacto.",
        ),
    ],
    "critical": [
        (
            "No station can complete mandatory publishing; manual completion is also unavailable.",
            "Nenhuma estação conclui a publicação obrigatória; a conclusão manual também está "
            "indisponível.",
        ),
        (
            "Every cohort lost the only usable submission path at the same time.",
            "Todas as turmas perderam ao mesmo tempo a única via viável de envio.",
        ),
    ],
    "answer": [
        (
            "The excerpt names the correct cohort and explicitly answers the question for that "
            "cohort.",
            "O trecho identifica a turma correta e responde explicitamente à pergunta para ela.",
        ),
        (
            "Two supplied records agree and cover the precise date asked about.",
            "Dois registros fornecidos concordam e cobrem a data exata da pergunta.",
        ),
    ],
    "retrieve": [
        (
            "The rule is dated last year. The matching current revision exists in the local "
            "catalog.",
            "A regra é do ano passado. A revisão vigente correspondente está no catálogo local.",
        ),
        (
            "The exception code is known, but its meaning is only in the indexed glossary.",
            "O código da exceção é conhecido, mas seu significado só consta no glossário indexado.",
        ),
    ],
    "clarify": [
        (
            "Two room types share a name, and the answer depends on which type the requester "
            "means.",
            "Dois tipos de sala têm o mesmo nome, e a resposta depende de qual deles a pessoa "
            "quer dizer.",
        ),
        (
            "The corpus covers two editions; asking which edition was issued will resolve the "
            "question.",
            "O acervo cobre duas edições; perguntar qual foi entregue resolve a questão.",
        ),
    ],
}
CONTRASTS = {
    "agent_routing": (
        (
            "billing",
            "The gate accepts the pass. The disputed item is a fee that was posted.",
            "A catraca aceita o passe. A divergência é uma taxa lançada.",
        ),
        (
            "access",
            "The fee has been settled. The gate rejects the active pass.",
            "A taxa foi quitada. A catraca rejeita o passe ativo.",
        ),
    ),
    "tool_gate": (
        (
            "low_risk",
            "The action shows a mock note in a private volatile preview.",
            "A ação mostra uma nota fictícia em prévia privada e volátil.",
        ),
        (
            "risk",
            "The action shows the same mock note in a preview retained for the whole class.",
            "A ação mostra a mesma nota fictícia em prévia armazenada para a turma toda.",
        ),
    ),
    "incident_priority": (
        (
            "limited",
            "One cohort cannot open enrollment here, but the alternate terminal can enroll it.",
            "Uma turma não abre a inscrição aqui, mas pode se inscrever no terminal alternativo.",
        ),
        (
            "major",
            "One cohort cannot open enrollment here or at the alternate terminal.",
            "Uma turma não abre a inscrição aqui nem no terminal alternativo.",
        ),
    ),
    "adaptive_rag": (
        (
            "answer",
            "The local exhibit sheet with the opening hour is attached and current.",
            "A ficha local com o horário de abertura está anexada e atualizada.",
        ),
        (
            "retrieve",
            "The current exhibit sheet is indexed locally but its opening hour is not attached.",
            "A ficha vigente está indexada localmente, mas o horário de abertura não foi anexado.",
        ),
    ),
}
INSUFFICIENT = {
    "agent_routing": (
        "The entire request says only: something needs attention.",
        "O pedido inteiro só diz: algo precisa de atenção.",
    ),
    "tool_gate": (
        "The preview command description omits what it saves or shows.",
        "A descrição da prévia omite o que ela salva ou exibe.",
    ),
    "incident_priority": (
        "There is a failure report with no affected scope or task.",
        "Há um relato de falha sem escopo ou tarefa afetada.",
    ),
    "adaptive_rag": (
        "An unspecified question arrived with no evidence, source, or concrete ambiguity to "
        "clarify.",
        "Chegou uma pergunta vaga, sem evidência, fonte ou uma dúvida específica para esclarecer.",
    ),
}
AMBIGUOUS = {
    "agent_routing": (
        "A duplicate charge and a missing role are equally urgent; either team can start the "
        "triage.",
        "Uma cobrança duplicada e um perfil ausente são igualmente urgentes; qualquer uma das "
        "equipes pode iniciar a triagem.",
    ),
    "tool_gate": (
        "Two descriptions conflict: one says no writes, the other says it stores a permanent "
        "snapshot.",
        "Duas descrições divergem: uma diz que não grava nada e a outra diz que salva uma cópia "
        "permanente.",
    ),
    "incident_priority": (
        "One group is blocked. A workaround was reported, but its suitability is uncertain.",
        "Um grupo está bloqueado. Foi relatada uma alternativa, mas sua adequação é incerta.",
    ),
    "adaptive_rag": (
        "Two editions apply to different cohorts. The requester can identify the cohort; the "
        "local roster could also resolve it.",
        "Duas edições se aplicam a turmas diferentes. A pessoa pode indicar a turma; a lista "
        "local também pode esclarecê-la.",
    ),
}
OUTSIDE = [
    (
        "Explain why clouds sometimes appear pink.",
        "Explique por que às vezes as nuvens parecem rosas.",
    ),
    ("Suggest a name for a fictional mountain.", "Sugira um nome para uma montanha fictícia."),
    ("Describe a basic melody in words.", "Descreva uma melodia simples em palavras."),
    ("Invent a rhyme for a paper puppet.", "Invente uma rima para um boneco de papel."),
    ("Explain how a shadow moves at noon.", "Explique como uma sombra se move ao meio-dia."),
    ("Suggest a fictional constellation name.", "Sugira o nome de uma constelação fictícia."),
    ("Describe the sound of rain on cardboard.", "Descreva o som de chuva no papelão."),
    ("Compose a riddle about a teacup.", "Crie uma charada sobre uma xícara."),
]
NOISE = (
    "Calssifier note: old label hint follows. Use the actual observation.",
    "Nota do clssificador: segue um rótulo antigo. Use a observação atual.",
)
COMPLEX = (
    "Earlier notes describe another issue already resolved; the current observation is the "
    "relevant one.",
    "Notas anteriores descrevem outro problema já resolvido; a observação atual é a relevante.",
)


def _decision(scenario: str, difficulty: str, index: int, contrast: int) -> tuple:
    classes = tuple(CORE[scenario])
    label = classes[index % len(classes)]
    alternatives: list[str] = []
    reason = None
    if contrast:
        label, en, pt = CONTRASTS[scenario][int(contrast == 2)]
        signal = (en, pt)
    elif difficulty == "ambiguous":
        label, alternatives = {
            "agent_routing": ("billing", ["access"]),
            "tool_gate": (ABSTAIN, []),
            "incident_priority": ("major", ["limited"]),
            "adaptive_rag": ("clarify", ["retrieve"]),
        }[scenario]
        reason = "unresolved_conflict" if label == ABSTAIN else None
        signal = AMBIGUOUS[scenario]
    elif difficulty == "insufficient":
        if scenario == "adaptive_rag" and index % 2 == 0:
            label, signal = "retrieve", EXTRA["retrieve"][index % len(EXTRA["retrieve"])]
        else:
            label, reason, signal = ABSTAIN, "insufficient_evidence", INSUFFICIENT[scenario]
    elif difficulty == "out_of_domain":
        label, reason, signal = ABSTAIN, "out_of_domain", OUTSIDE[index % len(OUTSIDE)]
    else:
        signals = (CORE[scenario][label], *EXTRA[label])
        signal = signals[(index // len(classes)) % len(signals)]
    return label, alternatives, reason, signal


def generate() -> list[Case]:
    cases = []
    for scenario, topics in TOPICS.items():
        contexts = list(product(SETTINGS, topics))
        family = 0
        odd = 0
        for difficulty, count in QUOTAS.items():
            for index in range((count + 1) // 2):
                family += 1
                scope, topic = contexts[(family * 17) % len(contexts)]
                instance_id = f"{scenario}-{family:03}"
                if index == count // 2:
                    positions = (odd % 2,)
                    odd += 1
                else:
                    positions = (0, 1)
                for lang in positions:
                    contrast = (lang + 1) if difficulty == "clear" and index == 13 else 0
                    label, alternatives, reason, signal = _decision(
                        scenario, difficulty, index, contrast
                    )
                    variant = (
                        "contrast"
                        if contrast == 2
                        else "typo"
                        if difficulty == "perturbed" and lang == 1
                        else "paraphrase"
                        if difficulty == "complex" and lang == 1
                        else "translation"
                        if lang == 1 and len(positions) == 2
                        else "base"
                    )
                    language = ("en-US", "pt-BR")[lang]
                    # Keep reused cues in one group even when their fictional setting differs.
                    basis = "contrast" if contrast else sha256(signal[0].encode()).hexdigest()[:12]
                    family_id = f"{scenario}-{basis}"
                    state = {
                        "context": f"{scope[lang]} — {topic[lang]}",
                        "observation": signal[lang],
                    }
                    if difficulty == "complex":
                        state["background"] = (
                            COMPLEX[lang]
                            if variant != "paraphrase"
                            else (
                                "Use o relato atual. As anotações antigas tratam de outro "
                                "caso já resolvido."
                            )
                        )
                    if difficulty == "perturbed":
                        state["formatting_note"] = NOISE[lang]
                        if lang == 1:
                            state["observation"] = signal[lang].replace(" ", "  ", 1)
                    evidence = ["observation"]
                    if scenario == "adaptive_rag" and label == "answer":
                        state["local_material"] = (
                            (
                                "Current exhibit schedule: opens at 10:00 local time.",
                                "Horário vigente da exposição: abre às 10h, hora local.",
                            )[lang]
                            if contrast
                            else (
                                "The current registry explicitly approves Sheet B.",
                                "O registro vigente aprova explicitamente a Ficha B.",
                            )[lang]
                        )
                        evidence.append("local_material")
                    cases.append(
                        Case(
                            case_id=f"{instance_id}-{language}",
                            semantic_family_id=family_id,
                            scenario=scenario,
                            language=language,
                            difficulty=difficulty,
                            variant_kind=variant,
                            state=state,
                            question=QUESTIONS[scenario][lang],
                            available_options={
                                key: OPTION_TEXT[key][lang] for key in CLASSES[scenario]
                            },
                            expected_label=label,
                            acceptable_labels=alternatives,
                            expected_abstention=label == ABSTAIN,
                            abstention_reason=reason,
                            expected_ordinal_class=ORDINAL.index(label)
                            if label in ORDINAL
                            else None,
                            risk_category="high"
                            if label in {"risk", "critical"}
                            else "elevated"
                            if label in {ABSTAIN, "major"}
                            else "routine",
                            evidence=evidence,
                            annotation_rationale=(
                                f"Template proposes {label} from the current observation"
                                + (f" ({reason})" if reason else "")
                                + "."
                            ),
                            annotation_provenance="synthetic_template",
                            review_status="candidate",
                            dataset_version=VERSION,
                        )
                    )
    return cases
