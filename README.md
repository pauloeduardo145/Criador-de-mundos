# 🌍 Criador de Mundos

Um aplicativo desktop desenvolvido em **Python** com **CustomTkinter**, criado para auxiliar escritores, roteiristas, mestres de RPG e criadores de universos fictícios na organização de suas histórias.

---

## 📸 Visão geral

O Criador de Mundos permite organizar todas as informações de um universo em um único lugar.

Com ele é possível criar histórias completas contendo personagens, capítulos, sistemas de poder, observações e referências visuais.

---

## ✨ Funcionalidades

* 📚 Gerenciamento de histórias
* 👤 Cadastro completo de personagens
* 🖼️ Imagem principal para personagens
* 🖼️ Galeria de imagens com descrição
* 🧬 Cadastro de espécies, cada uma com sua própria galeria de imagens (quantidade N, com descrição)
* 📖 Organização por capítulos
* ⚡ Sistema de poder
* 📝 Observações
* ✏️ Edição de todos os elementos
* 🗑️ Exclusão de histórias, personagens, capítulos e observações
* 🖼️ Mural (cada ferramenta abre em seu próprio Toplevel, com Ctrl+Z / Ctrl+Y):
  * 📅 Calendários personalizados (dias, semanas, meses, anos variáveis, visualização antes de salvar)
  * 📖 Dicionários que funcionam como fontes (letras desenhadas, atributos, visualização)
  * 🎨 Desenhar (camadas, pincel, formas, balde, salvamento automático, exportação png/jpeg/jpg/webp)
  * 🪐 Sistemas solares, planetas e galáxia (órbitas animadas, arrastar e soltar, distância em anos-luz)
  * 🗺 Mapas por espécie e planeta (zoom de continente até casas; bairros, cidades, países, fronteiras, ferrovias, estradas, rios e caminhos genéricos; terreno procedural regenerável; medição de distâncias; população, densidade e PIB por território; relatório em CSV; salvamento automático)
* 💾 Salvamento automático dos dados

## 🚀 Tecnologias utilizadas

* Python 3
* CustomTkinter
* Pillow (PIL)
* JSON
* UUID
* shutil
* tkinter

---

## 📂 Estrutura do projeto

```text
Criador-de-mundos/
│
├── .github/
│   └── workflows/
│       └── build.yml
│
├── build/
├── dist/
├── venv/
│
├── .gitignore
├── historia.py
├── historias.py
├── icone_planeta.ico
├── icone_planeta.png
├── interface.py
├── interface.spec
├── LICENSE
├── capitulo.py
├── arco.py
├── main.py
├── modelos.py
├── perfil.py
├── README.md
├── requirements.txt
├── storage.py
├── teste.py
├── updater.py
├── version.txt
└── widgets.py
```

---

## ⚙️ Instalação

Clone o repositório:

```bash
git clone https://github.com/pauloeduardo145/Criador-de-mundos.git
```

Entre na pasta:

```bash
cd Criador-de-mundos
```

Instale as dependências:

```bash
pip install -r requirements.txt
```

Execute:

```bash
python interface.py
```

---

## 📌 Em desenvolvimento

* Melhorias visuais
* Pesquisa de personagens
* Sistema de etiquetas
* Favoritos
* Exportação de projetos
* Estatísticas do universo
* Organização avançada

---

## 💡 Objetivo

Este projeto nasceu com o objetivo de facilitar a organização de universos fictícios, permitindo que autores concentrem todas as informações importantes em um único programa.

---

## 📜 Licença

Este projeto está sob a licença MIT.

---

## 👨‍💻 Autor

**Paulo Eduardo**

GitHub: https://github.com/pauloeduardo145
