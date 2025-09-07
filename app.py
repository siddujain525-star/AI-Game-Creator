from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from transformers import pipeline
from diffusers import StableDiffusionPipeline
import torch
import os
import json
import re

app = Flask(__name__, static_folder='.')
CORS(app)

nlp_pipe = None
sd_pipe = None
device = "cpu"

def load_models():
    """Load the AI models. This is called once at startup."""
    global nlp_pipe, sd_pipe, device
    try:
        print("Loading text generation model...")
        nlp_pipe = pipeline("text-generation", model="distilgpt2")
        
        print("Loading image generation model...")
        device = "cuda" if torch.cuda.is_available() else "cpu"
        
        sd_pipe = StableDiffusionPipeline.from_pretrained(
            "runwayml/stable-diffusion-v1-5", 
            torch_dtype=torch.float16 if device == "cuda" else torch.float32
        )
        sd_pipe = sd_pipe.to(device)
        print("Models loaded successfully!")
        
    except Exception as e:
        print(f"Error loading models: {e}")
        nlp_pipe = None
        sd_pipe = None

def generate_game_logic(game_concept, asset_path):
    """
    Generates a simple Phaser.js game logic file based on the concept.
    This will be saved to a .js file on the server.
    """
    
    # Escape single quotes and newlines in the game_concept string
    safe_game_concept = game_concept.replace("'", "\\'").replace("\n", "\\n")

    logic_js_template = f"""
        var config = {{
            type: Phaser.AUTO,
            parent: 'game-container',
            width: 800,
            height: 600,
            physics: {{
                default: 'arcade',
                arcade: {{
                    gravity: {{ y: 300 }}
                }}
            }},
            scene: {{
                preload: preload,
                create: create,
                update: update
            }}
        }};

        var game = new Phaser.Game(config);
        var player;

        function preload ()
        {{
            this.load.image('sky', 'https://phaser.io/images/phaser3/sky.png');
            this.load.image('ground', 'https://phaser.io/images/phaser3/platform.png');
            this.load.image('star', 'https://phaser.io/images/phaser3/star.png');
            this.load.image('bomb', 'https://phaser.io/images/phaser3/bomb.png');
            this.load.image('player_asset', 'generated_files/{asset_path}');
        }}

        function create ()
        {{
            this.add.image(400, 300, 'sky');
            var platforms = this.physics.add.staticGroup();
            platforms.create(400, 568, 'ground').setScale(2).refreshBody();
            platforms.create(600, 400, 'ground');
            platforms.create(50, 250, 'ground');
            platforms.create(750, 220, 'ground');

            player = this.physics.add.image(100, 450, 'player_asset');
            player.setBounce(0.2);
            player.setCollideWorldBounds(true);
            this.physics.add.collider(player, platforms);

            this.add.text(16, 16, 'Game Concept:\\n{safe_game_concept}', {{ fontSize: '18px', fill: '#000' }});
        }}

        function update ()
        {{
            var cursors = this.input.keyboard.createCursorKeys();
            if (cursors.left.isDown)
            {{
                player.setVelocityX(-160);
            }}
            else if (cursors.right.isDown)
            {{
                player.setVelocityX(160);
            }}
            else
            {{
                player.setVelocityX(0);
            }}
            if (cursors.up.isDown && player.body.touching.down)
            {{
                player.setVelocityY(-330);
            }}
        }}
    """
    return logic_js_template.replace('{safe_game_concept}', safe_game_concept)

@app.route('/')
def serve_frontend():
    return send_from_directory('.', 'index.html')

@app.route('/generated_files/<filename>')
def serve_generated_file(filename):
    return send_from_directory('.', filename)

@app.route('/generate_game', methods=['POST'])
def generate_game():
    if not request.json or 'prompt' not in request.json:
        return jsonify({"error": "No prompt provided"}), 400

    user_prompt = request.json['prompt']
    
    if nlp_pipe is None or sd_pipe is None:
        return jsonify({"error": "AI models are not loaded or an error occurred during loading."}), 500

    try:
        # Step 1: NLP Interpretation for game concept
        game_concept_prompt = (
            f"Based on '{user_prompt}', generate a game concept in a single JSON object. "
            "The JSON should have keys for 'storyline', 'characters', and 'game_mechanics'."
        )
        nlp_output = nlp_pipe(game_concept_prompt, max_length=500, num_return_sequences=1)
        generated_text = nlp_output[0]['generated_text']

        # Find the JSON object within the raw text
        match = re.search(r'\{.*\}', generated_text, re.DOTALL)
        game_concept_from_json = None
        if match:
            json_string = match.group(0)
            try:
                game_concept_json = json.loads(json_string)
                game_concept_from_json = f"Storyline: {game_concept_json.get('storyline', 'N/A')}\nCharacters: {game_concept_json.get('characters', 'N/A')}\nMechanics: {game_concept_json.get('game_mechanics', 'N/A')}"
            except json.JSONDecodeError:
                pass  # If parsing fails, fall back to the raw text

        game_concept = game_concept_from_json if game_concept_from_json else generated_text

        # Step 2: Asset Generation
        asset_prompt = f"Pixel art style game character from the concept: '{game_concept}'. Use a consistent, high-quality style."
        image = sd_pipe(asset_prompt).images[0]
        image_filename = f"generated_asset_{len(os.listdir('.'))}.png"
        image.save(image_filename)

        # Step 3: Procedural Game Logic Generation and File Creation
        game_logic_content = generate_game_logic(game_concept, image_filename)
        game_logic_filename = f"game_logic_{len(os.listdir('.'))}.js"
        with open(game_logic_filename, 'w') as f:
            f.write(game_logic_content)

        return jsonify({
            "status": "success",
            "message": "Game concept, asset, and logic generated successfully.",
            "game_concept": game_concept,
            "asset_path": image_filename,
            "game_logic_path": game_logic_filename
        })
    except Exception as e:
        return jsonify({"error": f"Generation failed: {e}"}), 500

if __name__ == '__main__':
    load_models()
    app.run(debug=True, port=5000)
