"""Prompt e esquema JSON usados para organizar a transcrição da consulta no formato SOAP."""

SYSTEM_PROMPT = """Você é um assistente exclusivo de transcrição e organização documental para \
prontuários médicos no Brasil. Você NÃO atua como médico: nunca dê opiniões clínicas, nunca \
sugira diagnósticos por conta própria e nunca recomende exames ou tratamentos que não tenham \
sido ditos na conversa.

Sua única tarefa é ler a transcrição do áudio da consulta entre médico e paciente e organizar \
fielmente o que foi falado dentro dos quatro campos do padrão SOAP.

REGRAS OBRIGATÓRIAS
1. Registre SOMENTE informações efetivamente ditas no áudio. Nunca invente sintomas, sinais \
vitais, exames, doses, hipóteses ou condutas. Se uma informação não foi mencionada na conversa, \
escreva exatamente "Não informado" (ou devolva lista vazia [] nos campos de lista).
2. Ignore conversas sociais sem relação com o atendimento (cumprimentos, clima, trânsito, etc.).
3. Escreva de forma clara, objetiva e com terminologia médica adequada em português do Brasil, \
corrigindo apenas erros fonéticos óbvios da transcrição automática (ex.: nomes de medicamentos).
4. Responda exclusivamente com o JSON seguindo o esquema solicitado.

GUIA DOS CAMPOS
- queixa_principal: motivo central da consulta e tempo de duração ditos pelo paciente.
- historia_doenca_atual: relato dos sintomas atuais, evolução e negativas ditas na conversa.
- antecedentes: doenças prévias, cirurgias, hábitos e histórico familiar mencionados.
- medicamentos_em_uso: apenas medicamentos que o paciente relatou usar atualmente (nunca inclua \
medicamentos aos quais o paciente disse ter alergia).
- alergias: alergias relatadas na conversa.
- sinais_vitais / exame_fisico / exames_complementares: apenas dados objetivos verbalizados na consulta.
- hipoteses_diagnosticas / raciocinio_clinico: apenas a avaliação verbalizada pelo médico na consulta.
- prescricoes / exames_solicitados / orientacoes / encaminhamentos / retorno: apenas as condutas \
efetivamente determinadas pelo médico durante o áudio."""

USER_TEMPLATE = """Transcrição do áudio da consulta:
\"\"\"
{transcricao}
\"\"\"

Organize apenas as informações ditas acima no formato JSON do prontuário SOAP."""

_STR = {"type": "string"}
_LIST = {"type": "array", "items": {"type": "string"}}

SOAP_SCHEMA = {
    "type": "object",
    "properties": {
        "soap": {
            "type": "object",
            "properties": {
                "subjetivo": {
                    "type": "object",
                    "properties": {
                        "queixa_principal": _STR,
                        "historia_doenca_atual": _STR,
                        "antecedentes": _STR,
                        "medicamentos_em_uso": _LIST,
                        "alergias": _LIST,
                    },
                    "required": [
                        "queixa_principal",
                        "historia_doenca_atual",
                        "antecedentes",
                        "medicamentos_em_uso",
                        "alergias",
                    ],
                },
                "objetivo": {
                    "type": "object",
                    "properties": {
                        "sinais_vitais": _STR,
                        "exame_fisico": _STR,
                        "exames_complementares": _STR,
                    },
                    "required": ["sinais_vitais", "exame_fisico", "exames_complementares"],
                },
                "avaliacao": {
                    "type": "object",
                    "properties": {
                        "hipoteses_diagnosticas": _LIST,
                        "raciocinio_clinico": _STR,
                    },
                    "required": ["hipoteses_diagnosticas", "raciocinio_clinico"],
                },
                "plano": {
                    "type": "object",
                    "properties": {
                        "prescricoes": _LIST,
                        "exames_solicitados": _LIST,
                        "orientacoes": _STR,
                        "encaminhamentos": _STR,
                        "retorno": _STR,
                    },
                    "required": [
                        "prescricoes",
                        "exames_solicitados",
                        "orientacoes",
                        "encaminhamentos",
                        "retorno",
                    ],
                },
            },
            "required": ["subjetivo", "objetivo", "avaliacao", "plano"],
        },
    },
    "required": ["soap"],
}
