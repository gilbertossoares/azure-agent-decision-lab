"""Build the Phase 3B corrective candidate revision from the immutable v0.1.0."""

import re
from dataclasses import dataclass

from experiments.phase3.dataset import digest
from experiments.phase3.schema import Case

VERSION = "0.2.0"
RAG_FIELDS = ("user_question", "retrieved_documents", "conversation_context", "retrieval_attempts")
Pair = tuple[str, str]


@dataclass(frozen=True)
class Topic:
    name: Pair
    question: Pair
    fact: Pair
    related: Pair
    detail: Pair
    values: tuple[Pair, ...]


TOPICS = (
    Topic(
        ("badge renewal", "renovação de crachá"),
        (
            "How many days before expiry may I renew my badge?",
            "Com quantos dias de antecedência posso renovar meu crachá?",
        ),
        (
            "Renewal opens {value} days before the badge expires.",
            "A renovação abre {value} dias antes de o crachá vencer.",
        ),
        (
            "The badge may be collected at the same desk where it was issued.",
            "O crachá pode ser retirado no mesmo balcão em que foi emitido.",
        ),
        (
            "Keep the temporary badge until the new badge is collected.",
            "Guarde o crachá provisório até retirar o novo.",
        ),
        tuple((str(n), str(n)) for n in (3, 5, 7, 10, 12, 14, 21, 28)),
    ),
    Topic(
        ("room access", "acesso a salas"),
        ("Which entrance should I use for this room?", "Qual entrada devo usar para esta sala?"),
        ("Use the entrance beside the {value}.", "Use a entrada ao lado de {value}."),
        (
            "The room number appears on the door, and the map marks the evacuation exits.",
            "O número da sala está na porta, e o mapa indica as saídas de emergência.",
        ),
        (
            "The corridor between the two doors is kept clear during sessions.",
            "O corredor entre as duas portas fica desobstruído durante as atividades.",
        ),
        (
            ("courtyard", "um pátio"),
            ("reception desk", "uma recepção"),
            ("lockers", "alguns armários"),
            ("stairs", "uma escada"),
            ("ramp", "uma rampa"),
            ("ticket desk", "uma bilheteria"),
            ("garden", "um jardim"),
            ("lift", "um elevador"),
        ),
    ),
    Topic(
        ("poster sizing", "tamanho de cartazes"),
        ("How wide should the poster be?", "Qual deve ser a largura do cartaz?"),
        (
            "The poster width must be {value} centimeters.",
            "O cartaz deve ter {value} cm de largura.",
        ),
        (
            "The frame holds portrait posters and has an adjustable clip.",
            "A moldura aceita cartazes na vertical e tem uma presilha ajustável.",
        ),
        (
            "Keep the identification strip within the bottom margin.",
            "Mantenha a faixa de identificação dentro da margem inferior.",
        ),
        tuple((str(n), str(n)) for n in (24, 28, 32, 36, 40, 48, 56, 64)),
    ),
    Topic(
        ("archive retention", "retenção de arquivos"),
        (
            "How long are draft files retained?",
            "Por quanto tempo os arquivos de rascunho são guardados?",
        ),
        (
            "Draft files are retained for {value} days.",
            "Os rascunhos são guardados por {value} dias.",
        ),
        (
            "Archived files can be searched by title or creation date.",
            "Os arquivos podem ser pesquisados por título ou data de criação.",
        ),
        (
            "Version notes stay attached to a draft while it is in the archive.",
            "As notas de versão ficam anexadas ao rascunho enquanto ele estiver no arquivo.",
        ),
        tuple((str(n), str(n)) for n in (7, 15, 21, 30, 45, 60, 90, 120)),
    ),
    Topic(
        ("practice deadlines", "prazos de prática"),
        (
            "What is the submission cutoff for the practice exercise?",
            "Qual é o horário limite de entrega do exercício prático?",
        ),
        (
            "The submission cutoff is {value} local time.",
            "A entrega encerra às {value}, no horário local.",
        ),
        (
            "The submission receipt displays the date and the exercise number.",
            "O recibo da entrega mostra a data e o número do exercício.",
        ),
        (
            "The worksheet remains visible in the practice area throughout the session.",
            "A folha do exercício permanece visível na área de prática durante a atividade.",
        ),
        tuple(
            (v, v) for v in ("09:30", "10:15", "11:45", "13:10", "14:30", "15:40", "17:00", "18:20")
        ),
    ),
    Topic(
        ("print limits", "limites de impressão"),
        ("How many pages may I print per job?", "Quantas páginas posso imprimir por tarefa?"),
        (
            "Each print job may contain up to {value} pages.",
            "Cada tarefa de impressão pode ter até {value} páginas.",
        ),
        (
            "The print queue accepts double-sided documents and previews orientation.",
            "A fila de impressão aceita frente e verso e mostra a orientação na prévia.",
        ),
        (
            "A completed job remains in the queue history until the end of the session.",
            "Uma tarefa concluída fica no histórico da fila até o fim da sessão.",
        ),
        tuple((str(n), str(n)) for n in (4, 6, 8, 10, 12, 16, 20, 24)),
    ),
    Topic(
        ("map versions", "versões de mapas"),
        ("Which map revision should I use today?", "Qual revisão do mapa devo usar hoje?"),
        (
            "The map approved for today's exercise is revision {value}.",
            "O mapa aprovado para o exercício de hoje é a revisão {value}.",
        ),
        (
            "The map legend is on the reverse, and inset panels use the same grid.",
            "A legenda fica no verso, e os quadros ampliados usam a mesma grade.",
        ),
        (
            "The index lists the sectors in clockwise order from the main entrance.",
            "O índice lista os setores no sentido horário a partir da entrada principal.",
        ),
        tuple((v, v) for v in ("C2", "D3", "E4", "F5", "G6", "H7", "J8", "K9")),
    ),
    Topic(
        ("exhibit openings", "abertura de exposições"),
        ("At what time does the exhibit open?", "A que horas a exposição abre?"),
        (
            "The exhibit opens at {value} local time.",
            "A exposição abre às {value}, no horário local.",
        ),
        (
            "The entrance line forms on the covered side of the gallery.",
            "A fila da entrada se forma no lado coberto da galeria.",
        ),
        (
            "An introduction to the exhibit is available beyond the entrance.",
            "Uma apresentação sobre a exposição está disponível após a entrada.",
        ),
        tuple(
            (v, v) for v in ("08:10", "09:25", "10:40", "11:55", "13:05", "14:50", "16:10", "17:35")
        ),
    ),
    Topic(
        ("layout templates", "modelos de layout"),
        (
            "Which layout template should I use for this handout?",
            "Qual modelo de layout devo usar para este material?",
        ),
        ("Use the {value} template for the handout.", "Use o modelo {value} para o material."),
        (
            "The template list shows page orientation and a thumbnail for each layout.",
            "A lista de modelos mostra a orientação e uma miniatura de cada layout.",
        ),
        (
            "The template preview includes the area reserved for a title.",
            "A prévia do modelo indica o espaço reservado para o título.",
        ),
        (
            ("Slate", "Ardósia"),
            ("Paper", "Papel"),
            ("Grid", "Grade"),
            ("Linen", "Linho"),
            ("Clay", "Argila"),
            ("Reed", "Junco"),
            ("Fog", "Névoa"),
            ("Sand", "Areia"),
        ),
    ),
    Topic(
        ("catalog tags", "etiquetas de catálogo"),
        (
            "Which catalog tag should I apply to this entry?",
            "Qual etiqueta de catálogo devo aplicar a este item?",
        ),
        ("Apply the {value} tag to this entry.", "Aplique a etiqueta {value} a este item."),
        (
            "The tag editor displays existing tags before saving a new entry.",
            "O editor mostra as etiquetas existentes antes de salvar um novo item.",
        ),
        (
            "A tag can be removed from editing mode without deleting an entry.",
            "Uma etiqueta pode ser retirada no modo de edição sem excluir o item.",
        ),
        (
            ("Sketch", "Esboço"),
            ("Draft", "Rascunho"),
            ("Reference", "Referência"),
            ("Sample", "Amostra"),
            ("Archive", "Arquivo"),
            ("Display", "Mostra"),
            ("Workshop", "Oficina"),
            ("Notes", "Notas"),
        ),
    ),
)
ROUTING_CONTEXT = {
    "agent_routing-001": (
        "I can open the workspace. The renewal posted twice, and I need a credit.",
        "Consigo abrir o espaço de trabalho. A renovação foi lançada duas vezes "
        "e preciso de um crédito.",
    ),
    "agent_routing-002": (
        "My new role cannot sign in to the workspace. Please restore my membership.",
        "Meu novo perfil não consegue entrar no espaço de trabalho. Preciso recuperar o acesso.",
    ),
}
SELECTOR = {
    "adaptive_rag-500f1708e896": ("member or visitor", "membro ou visitante"),
    "adaptive_rag-2461917af8cb": ("indoor or outdoor group", "turma interna ou externa"),
    "adaptive_rag-57c3fccdc8f5": ("first or second edition", "primeira ou segunda edição"),
    "adaptive_rag-1b525877cf9f": ("morning or afternoon group", "turma da manhã ou da tarde"),
}


def _rag_input(case: Case) -> tuple[dict[str, str], str, list[str]]:
    language = int(case.language == "pt-BR")
    instance = int(case.case_id.split("-")[1])
    scope, name = case.state["context"].split(" — ", 1)
    topic = next(item for item in TOPICS if item.name[language] == name)
    value = topic.values[(instance - 1) // 10][language]
    alternate = topic.values[((instance - 1) // 10 + 3) % 8][language]
    fact = topic.fact[language].format(value=value)
    contrary = topic.fact[language].format(value=alternate)
    question = topic.question[language]
    context = (f"I'm working on the {scope}.", f"Estou participando de {scope}.")[language]
    related = topic.related[language]
    attempt = (
        f"Looked up {name} in the exercise materials.",
        f"Consultei o material do exercício sobre {name}.",
    )[language]
    document = related
    tag = case.expected_label
    evidence = ["user_question", "retrieved_documents", "conversation_context"]
    family = case.semantic_family_id
    if tag == "answer":
        document = fact
        if family.endswith("2550729bf5be"):
            document += (
                "\nThe session bulletin repeats this rule: ",
                "\nO boletim da atividade repete a regra: ",
            )[language] + fact
        if family.endswith("8e0d6a8cf6cb"):
            context += (
                " This query is for the group listed on the current sheet.",
                " A consulta é para a turma indicada na ficha vigente.",
            )[language]
    elif tag == "retrieve":
        source = ("session index", "índice da atividade")[language]
        if family.endswith("945eff6e166d"):
            source = ("reference glossary", "glossário de referência")[language]
        if family.endswith("d2e6406288ca"):
            document = ("Last year's edition: ", "Edição do ano passado: ")[language] + contrary
        context += (
            f" The local {source} lists the current entry for {name}; I have not opened it.",
            f" O {source} local indica a entrada vigente sobre {name}; "
            "ainda não abri essa entrada.",
        )[language]
        if case.difficulty == "insufficient":
            attempt += (
                " The search preview stopped before the applicable entry.",
                " A prévia da busca terminou antes da entrada aplicável.",
            )[language]
        evidence.append("retrieval_attempts")
    elif tag == "clarify":
        first, second = SELECTOR[family][language].split(" or " if language == 0 else " ou ")
        document = f"{first.capitalize()}: {fact}\n{second.capitalize()}: {contrary}"
        context += (
            f" The applicable group is {first} or {second}. I haven't said which.",
            f" O grupo aplicável é {first} ou {second}. Não informei qual.",
        )[language]
        if family.endswith("1b525877cf9f"):
            attempt += (
                " The local roster is also available.",
                " A lista de turmas local está disponível.",
            )[language]
            evidence.append("retrieval_attempts")
    elif case.abstention_reason == "out_of_domain":
        tag = "out_of_domain"
        question = case.state["observation"]
        context += (
            " The local collection only covers the exercise materials.",
            " O acervo local cobre apenas o material do exercício.",
        )[language]
    elif instance % 2:
        document = (
            f"Two signed notes for the same session and date:\n{fact}\n{contrary}",
            f"Duas notas assinadas da mesma atividade e data:\n{fact}\n{contrary}",
        )[language]
        context += (
            " Both notes have the same revision. The index identifies neither as current.",
            " As duas notas têm a mesma revisão. O índice não indica qual está vigente.",
        )[language]
        tag = "conflict_without_precedence"
    else:
        question = ("What is the applicable rule?", "Qual é a regra aplicável?")[language]
        context = (
            "The exercise is not identified in the conversation. "
            "Nothing connects this result to the request.",
            "A conversa não identifica a atividade. Nada vincula este resultado ao pedido.",
        )[language]
        tag = "underspecified_request"
    # Vary document lengths independently of the three-class cycles in the source templates.
    detail_level = instance % 4
    extra = []
    if detail_level and document != related:
        extra.append(related)
    if detail_level >= 2:
        extra.append(topic.detail[language])
    if detail_level == 3:
        extra.append(
            (
                f"The exercise binder files this material under {name} for the {scope}.",
                f"O fichário da atividade arquiva este material sob {name} para {scope}.",
            )[language]
        )
    if extra:
        document += "\n" + " ".join(extra)
    if case.difficulty == "complex":
        context += (
            " The earlier message was about a separate exercise.",
            " A mensagem anterior tratava de outra atividade.",
        )[language]
    if case.difficulty == "perturbed":
        question = "  " + question.replace(" ", "  ", 1)
        attempt = attempt.replace(" ", "  ", 1)
    state = dict(zip(RAG_FIELDS, (question, document, context, attempt), strict=True))
    return state, tag, evidence


def revise(cases: list[Case]) -> tuple[list[Case], list[dict]]:
    revised = []
    changes = []
    for before in cases:
        if before.review_status != "candidate" or before.dataset_version != "0.1.0":
            raise ValueError("The corrective revision requires the original v0.1.0 candidates.")
        fields = before.model_dump()
        fields["dataset_version"] = VERSION
        variant_id = re.sub(r"-(?:en-US|pt-BR)$", "", before.case_id)
        if before.scenario == "adaptive_rag":
            state, pattern, evidence = _rag_input(before)
            fields.update(state=state, evidence=evidence)
            if pattern == "conflict_without_precedence":
                fields["abstention_reason"] = "unresolved_conflict"
            fields["annotation_rationale"] = {
                "answer": (
                    "The retrieved material supplies the requested fact for the stated exercise."
                ),
                "retrieve": "The current fact is missing and a specific local source is available.",
                "clarify": (
                    "A missing distinction changes which otherwise relevant passage applies. "
                    "Ask for the missing scope."
                ),
                "out_of_domain": "The request is outside the described local collection.",
                "underspecified_request": (
                    "No identified exercise or specific applicable evidence supports a decision."
                ),
                "conflict_without_precedence": (
                    "Equally current notes contradict each other with no indicated precedence."
                ),
            }[pattern]
            reason = f"rag_uniform_inputs/{pattern}"
        elif variant_id in ROUTING_CONTEXT:
            fields["state"]["observation"] = ROUTING_CONTEXT[variant_id][
                int(before.language == "pt-BR")
            ]
            reason = "routing_legitimate_workspace_mention_on_billing_or_access"
        else:
            reason = "version_metadata_only"

        after = Case.model_validate(fields)
        revised.append(after)
        changes.append(
            {
                "case_id": before.case_id,
                "from_sha256": digest(before.model_dump_json().encode()),
                "to_sha256": digest(after.model_dump_json().encode()),
                "changed_fields": sorted(
                    key for key, value in before.model_dump().items() if fields[key] != value
                ),
                "reason": reason,
            }
        )
    return revised, changes
