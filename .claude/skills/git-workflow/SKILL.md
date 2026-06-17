---
name: git-workflow
description: Padroniza o fluxo de Git e GitHub do Apiário Dev — commits em português brasileiro com Conventional Commits referenciando issue/task, proibição de commits diretos em main (sempre via branch + PR), checagem do GitHub CLI (gh) e PRs com critérios de aceite. Use sempre que o agente for executar `git commit`, `git push`, criar branches/PRs, ou discutir mensagens de commit/PR.
---

# Fluxo de Git e GitHub — Apiário Dev

Este skill é obrigatório sempre que houver qualquer interação com Git ou GitHub: criar branches, commitar, push, abrir/atualizar PRs, redigir mensagens de commit ou descrição de PR.

## 1. Nunca commitar em `main`

Antes de qualquer `git commit`, **verifique a branch atual**:

```bash
git rev-parse --abbrev-ref HEAD
```

Se o resultado for `main` (ou `master`):

1. **Pare.** Não execute o commit.
2. Crie uma branch com nome descritivo, em kebab-case, prefixada pelo tipo do trabalho e referenciando a issue quando houver:
   - `feat/123-nome-curto`
   - `fix/456-corrige-foo`
   - `docs/789-atualiza-readme`
   - `chore/000-ajusta-config`
3. Mova as alterações para a nova branch:

```bash
git checkout -b feat/123-nome-curto
```

Só então prossiga com o commit.

## 2. Commits em português brasileiro com Conventional Commits

**Idioma:** todas as mensagens de commit (título e corpo) devem ser escritas em português brasileiro. Sem misturar inglês no título.

**Formato:** siga o padrão Conventional Commits, com escopo entre parênteses e sem dois-pontos após o tipo (segue convenção já usada no repositório — ver `git log`):

```
<tipo>(<escopo>) <descrição curta no imperativo, em pt-BR> (#<issue>)

<corpo opcional explicando o porquê — não o quê>

Refs: #<issue>
```

**Tipos permitidos:** `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`, `revert`.

**Regras de redação:**

- Título no imperativo presente: "adiciona", "corrige", "remove", "atualiza" — **não** "adicionado", "adicionando".
- Sem ponto final no título.
- Máximo 72 caracteres no título.
- Letra minúscula após o tipo/escopo.

**Exemplos válidos:**

```
feat(api) adiciona endpoint de listagem de pedidos (#123)
fix(checkout) corrige cálculo de frete para CEPs do Norte (#456)
docs(readme) atualiza instruções de setup local (#789)
chore(deps) atualiza dependências do front-end (#101)
```

## 3. Sempre referenciar uma issue/task

**Toda mensagem de commit deve referenciar uma issue ou task.** Se o usuário não informou o número:

1. Pergunte: _"Qual issue/task este commit referencia?"_
2. Se não houver issue ainda, ofereça criar uma com `gh issue create` antes de commitar.
3. Não invente número de issue.

A referência aparece **no título** (`(#123)`) e pode ser reforçada no rodapé com `Refs: #123` ou `Closes: #123` quando o commit fecha a issue.

## 4. Verifique o GitHub CLI (`gh`) antes de operações no GitHub

Antes de qualquer operação que envolva o GitHub (abrir PR, criar issue, comentar, revisar):

```bash
command -v gh >/dev/null && gh auth status
```

Se `gh` não estiver instalado, **recomende a instalação ao usuário** com instruções específicas para a plataforma e **não tente alternativas via API HTTP**:

- **Linux (Debian/Ubuntu):** `sudo apt install gh`
- **Linux (Fedora/RHEL):** `sudo dnf install gh`
- **macOS:** `brew install gh`
- **Outros:** ver https://cli.github.com/

Após instalar: `gh auth login`.

Se `gh` estiver instalado mas não autenticado, oriente o usuário a executar `gh auth login` (comando interativo — não execute pelo agente).

## 5. Pull Requests com critérios de aceite

**Nunca faça merge direto.** Toda mudança vai por PR. Ao abrir um PR para uma mudança de código (qualquer coisa que não seja apenas docs triviais), use `gh pr create` com a estrutura abaixo:

````markdown
## Resumo

<1-3 linhas explicando o que muda e por quê. Referencie a issue: Closes #123.>

## Mudanças

- <bullet 1>
- <bullet 2>

## Changelog

Resumo em português brasileiro das mudanças para a notificação do Discord. Deve ser conciso (2-5 bullets), pensado para leitura rápida nos canais. Utilize emojis para tornar a leitura mais leve.

- <bullet 1>
- <bullet 2>

Exemplo:

```
- Adiciona endpoint GET /api/v1/orders para listagem de pedidos
- Adiciona testes de integração para o novo endpoint
```

## Critérios de Aceite

Passos que o revisor pode seguir para validar o comportamento introduzido:

- [ ] Dado <contexto>, quando <ação>, então <resultado esperado>
- [ ] <cenário de borda 1>
- [ ] <cenário de borda 2>

## Como testar localmente

```bash
<comandos para subir/rodar a feature>
```
````

### Labels obrigatórias

**Todo PR deve ter pelo menos uma label `project:*`** que indica qual(is) sub-projeto(s) a mudança afeta:

| Label | Projeto |
|-------|---------|
| `project:api` | API Go backend |
| `project:plataforma` | React platform app |
| `project:website` | Website Astro/Tailwind |
| `project:admin` | Admin panel |
| `project:desktop` | Tauri desktop app |
| `project:harness` | CLI harness (npx apiario) |

As labels são usadas pelo workflow `pr-check.yml` (bloqueia merge sem label) e pelo `notify-discord.yml` (roteia notificações para os canais corretos no Discord).

**Sempre adicione a label `project:*` ao abrir o PR.** Use o comando:

```bash
gh pr edit <NÚMERO> --add-label "project:api"
```

Ou adicione via interface web na aba de labels.

## Notas para o revisor (opcional)

<decisões de design, trade-offs, pontos de atenção>

````

**Regras dos critérios de aceite:**
- Escritos em pt-BR.
- Verificáveis (não vagos como "funciona corretamente").
- Cobrir caminho feliz **e** ao menos um caso de borda relevante.
- Em PRs de bugfix, incluir o cenário de reprodução do bug e o resultado correto após a correção.
- Em PRs apenas de docs/chore sem mudança de comportamento, escreva `N/A — mudança sem efeito em runtime` na seção de critérios de aceite, mas **mantenha a seção**.

**Comando de criação:**

```bash
gh pr create --title "<tipo>(<escopo>) <descrição> (#<issue>)" --body "$(cat <<'EOF'
## Resumo
...
EOF
)"
````

O título do PR segue o mesmo padrão do commit.

## 6. Checklist mental antes de cada `git commit`

1. Estou em uma branch que **não é** `main`?
2. A mensagem está em **português brasileiro**?
3. Sigo o formato Conventional Commits com escopo?
4. **Referencio uma issue** (`#NNN`) no título?
5. O título está no imperativo, ≤72 caracteres, sem ponto final?

Se qualquer resposta for "não", corrija antes de commitar.

## 7. O que **não** fazer

- Não use `--no-verify` para pular hooks.
- Não use `git commit --amend` em commits já enviados ao remoto, exceto se o usuário pedir explicitamente.
- Não force push (`--force`) em `main` jamais; em outras branches, prefira `--force-with-lease` e só com autorização do usuário.
- Não adicione trailer `Co-Authored-By` (preferência do usuário registrada).
- Não abra PR sem critérios de aceite preenchidos.
