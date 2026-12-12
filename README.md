# Backup de Fotos

Programa para Windows que pega o backup do Google Fotos (Google Takeout, vários `.zip`), confere se cada
arquivo está íntegro e monta **uma pasta só, sem duplicatas, organizada por ano e mês**.

Roda inteiro no seu computador: não envia nada para a internet e não pede a senha da sua conta Google.

## O problema

O Takeout entrega as fotos espalhadas em partes `.zip`, com pastas por ano e por álbum, a mesma foto repetida
em vários lugares e os dados de cada uma (como a data) em arquivos `.json` separados. Extraindo à mão, é
difícil saber se veio tudo e se nada chegou corrompido.

## O que ele faz

**Conferir e extrair**

- Lê os `.zip` direto, sem precisar extrair antes, e testa a integridade de cada arquivo (CRC e conteúdo).
- Casa cada foto com o seu `.json` e descobre a data (dados da própria foto, `.json`, vídeo ou nome).
- Grava cada conteúdo uma vez só e confere a cópia por SHA-256.
- Monta as pastas por ano e mês (`2023\07 - julho\`), com o nome começando pela data e hora.
- Pode parar e continuar depois, e acrescentar um Takeout novo sem mexer no que já está na biblioteca.
- Se o disco encher, continua em outro (biblioteca em partes).
- Gera um relatório em HTML e CSV: o que foi copiado, o que é repetido e o que veio com defeito.

**Ferramentas avulsas** (na janela)

- **Procurar duplicados** em pastas à sua escolha: arquivos idênticos, fotos parecidas (outro tamanho,
  compressão, giradas), mesmo nome e tamanho, ou mesma hora de captura, com revisão lado a lado.
- **Juntar e organizar pastas** de qualquer origem numa só, por data, sem precisar do Takeout.
- **Desfazer** as últimas operações que moveram arquivos.

## Cuidado com os seus arquivos

- Os `.zip` do Takeout são só lidos; o programa nunca os altera nem apaga.
- Ele **nunca apaga de vez** um arquivo seu. O que sai do lugar, só quando você confirma, vai para a pasta
  `Quarentena backup-fotos` no mesmo disco, de onde dá para desfazer. Apagar a quarentena é decisão sua.
- Nada é substituído: nome repetido ganha ` (2)`.

## Situação do projeto

Projeto pessoal, em desenvolvimento. Há testes automatizados com arquivos inventados, mas **nem tudo foi
experimentado com bibliotecas reais**. O que está testado, e como, está em
[`docs/ja-implementado.md`](docs/ja-implementado.md); o que falta, em [`docs/PENDENCIAS.md`](docs/PENDENCIAS.md).

Antes de usar em fotos importantes, guarde os `.zip` originais e confira o resultado.

## Como baixar o Takeout

1. Em [takeout.google.com](https://takeout.google.com), escolha só **Google Fotos**, formato **.zip**.
2. Coloque todas as partes na mesma pasta, sem renomear e **sem extrair**.
3. Reserve espaço: os `.zip` mais a biblioteca ocupam cerca do dobro do tamanho das fotos.

### Opção que prefiro: mandar o Takeout para o OneDrive

Baixar à mão várias partes grandes é cansativo. Dá um pouco de malabarismo para configurar, mas achei melhor
deixar o OneDrive trazer os arquivos, **porque ele sincroniza sozinho**: não preciso clicar em cada parte nem
ficar vigiando o download.

1. No Takeout, em "Transferir para" (o destino da exportação), escolha **Adicionar ao OneDrive** e autorize o
   acesso.
2. No computador, deixe o aplicativo do OneDrive instalado e conectado à mesma conta.
3. Quando a exportação aparecer no OneDrive, clique com o botão direito na pasta dela e escolha **Sempre manter
   neste dispositivo**. Sem isso, os `.zip` podem ficar só na nuvem.
4. Espere a sincronização terminar e aponte o programa para essa pasta.

Atenção: os `.zip` precisam caber no seu OneDrive (o plano gratuito costuma ser pequeno para isso) e também no
disco do computador.

## Instalação

Precisa de Windows e [Python](https://www.python.org/downloads/) 3.12 ou mais novo (com Tkinter, que já vem no
instalador padrão). No PowerShell:

```powershell
git clone https://github.com/biscalchin-junior/backup-de-fotos.git
cd backup-de-fotos
python -m venv .venv
.venv\Scripts\python -m pip install -e .
```

## Uso

Janela (o jeito recomendado):

```powershell
.venv\Scripts\backup-fotos-janela
```

Escolha a pasta dos `.zip` e a pasta da biblioteca, clique em **Conferir e extrair** e depois em **Ver o
relatório**. A biblioteca sugerida é `Imagens\Fotos organizadas`.

Linha de comando (faz a extração em etapas separadas):

```powershell
.venv\Scripts\backup-fotos verificar "D:\Takeout"   # testa os zips
.venv\Scripts\backup-fotos conferir                  # confere o conteúdo e separa os repetidos
.venv\Scripts\backup-fotos organizar --simular       # mostra o que faria
.venv\Scripts\backup-fotos organizar                 # copia e gera o relatório
.venv\Scripts\backup-fotos --help                    # todos os comandos
```

## Desenvolvimento

```powershell
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python check.py   # ruff, formatação e testes
```

Os testes criam os próprios arquivos; nunca use fotos reais neles.

## Licença

[MIT](LICENSE): pode usar, copiar e modificar, mantendo o aviso de autoria. Sem garantia.
