---
tipo: leiame
area: SWM
tags: [SWM, automacao, ted]
atualizado: 2026-12-23
---

# Para publicar: assinante do Clicksign na TED para terceiro

Base: repositório de deploy (commit `c4705b7`, 19/11/2026). **Não publicado.** Mudam só `app.py`, `sheets.py` e `email_notif.py`.

- TED para terceiro pede quem assina (obrigatório), a partir da aba `Assinantes`. Conta sem ninguém: nome, CPF/CNPJ e e-mail à mão. Em conta conjunta basta um.
- Terceiro = CPF/CNPJ do destino diferente do titular, cotitular ou empresa da conta. Sem dado para comparar, o app pergunta.
- Grava em `Solicitacoes` T (`finalidade`, que não era gravada) e U (`assinante_clicksign`), e mostra no e-mail do middle@ e na tela final.
- Aba `Assinantes` (criada em 23/12/2026, 141 linhas): conta_btg, nome, cpf_cnpj, email, papel. Fonte: cadastro da API do BTG. Papel `Empresa` serve só para comparar o CNPJ. Carga única: conta nova precisa ser acrescentada.
- Teste: tela completa com dados fictícios e planilha simulada, 15 verificações sem falha.

## Ordem para publicar
1. ~~Criar o cabeçalho `assinante_clicksign` em `Solicitacoes!U1`~~ feito em 23/12/2026.
2. Subir os 3 arquivos no repositório.
3. Conferir uma TED para terceiro real.

Falta depois: levar o campo ao card do Notion e ao e-mail do time (`ted_to_notion_novo.py`, servidor).
