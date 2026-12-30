# Como contribuir

1. Abra uma *issue* contando o problema ou a ideia.
2. Faça um *fork*, crie um ramo e mande um *pull request* pequeno, com um assunto só.
3. Diga em qual versão do Mint e do XFCE testou. Para mudança visual, mande imagem de antes e depois.

Nada entra direto no ramo `main`: toda alteração entra por *pull request* e precisa da aprovação do dono do projeto.

## Regras do código
- Sem `sudo` dentro dos scripts de usuário (`instalar.sh`, `restaurar.sh`, `winapps/instalar-winapps.sh`, `winapps/remover-winapps.sh`, `otimizar/otimizar-usuario.sh`). O que precisa de administrador fica separado e bem visível (`winapps/preparar-programas.sh`, `otimizar/otimizar-sistema.sh`, `sistema/instalar-sistema.sh`, `sistema/desfazer-sistema.sh`).
- Nunca `shell=True` nem texto de arquivo dentro de comando de shell.
- Nada residente em memória sem motivo forte: o alvo é computador fraco (por exemplo, `win11-abrir-programa` delega a limpeza final para `finalizar.sh`).
- Tudo o que um instalador ou script de otimização muda precisa poder ser desfeito (`restaurar.sh`, `winapps/remover-winapps.sh`, `--desfazer`).
- Textos simples, em português do Brasil (e mantenha o `README.en.md` atualizado quando mudar a documentação principal).
- Não inclua nomes de pessoas, e-mails pessoais nem caminhos `/home/...` reais nos arquivos do repositório.
- Não envie arquivos da Microsoft (fontes, ícones, sons, papéis de parede ou executáveis) nem código sem licença compatível.

## Conferência automática
Todo *pull request* roda o workflow `.github/workflows/conferir.yml`, que verifica:
- `bash -n` em todos os arquivos `.sh`
- `py_compile` em todos os arquivos `.py` e nos scripts Python sem extensão (identificados pelo *shebang*)

Para rodar os testes unitários: `python3 -m unittest -v testes/teste_unitario.py`.

Ao contribuir, você concorda em licenciar sua parte sob a licença MIT (ou GPL-3.0 dentro de `tema/`).

## Falhas de segurança
Não abra uma *issue* pública. Use **Security > Report a vulnerability** no GitHub.
