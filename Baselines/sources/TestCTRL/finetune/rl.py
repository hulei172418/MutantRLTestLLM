# coding=utf-8
# Copyright 2022 The HuggingFace Inc. team. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
from dataclasses import dataclass, field
from typing import Optional
import argparse
import os
import torch
from accelerate import Accelerator
from datasets import load_dataset
from peft import LoraConfig
from tqdm import tqdm
from transformers import Adafactor, AutoTokenizer, HfArgumentParser, pipeline, GPT2Config, GPT2ForSequenceClassification, GPT2Tokenizer

from trl import AutoModelForCausalLMWithValueHead, PPOConfig, PPOTrainer, set_seed
from trl.core import LengthSampler

tqdm.pandas()

# Below is an example function to build the dataset. In our case, we use the IMDB dataset
# from the `datasets` library. One should customize this function to train the model on
# its own dataset.
def build_dataset(
    tokenizer,train_dataset
    # dataset_name="lvwerra/stack-exchange-paired",
):
    num_proc = 24

    def preprocess_function(examples):
        new_examples = {
            "query": [],
            "input_ids": [],
        }
        for fm in examples["gpt_cot_filter"]:
            query = "Focal method: " + fm + "\n\nTest case: "
            tokenized_question = tokenizer(query, truncation=True)
            new_examples["query"].append(query)
            new_examples["input_ids"].append(tokenized_question["input_ids"])

        return new_examples

    ds = train_dataset.map(
        preprocess_function,
        batched=True,
        num_proc=num_proc,
        # remove_columns=original_columns,
    )
    ds = ds.filter(lambda x: len(x["input_ids"]) < 512, batched=False)

    ds.set_format(type="torch")
    return ds


def collator(data):
    return dict((key, [d[key] for d in data]) for key in data[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base_model_name", type=str, default="../checkpoints_testcase/codellama_rule_nlp_50k/")
    parser.add_argument("--base_tokenizer_name", type=str, default="../checkpoints_testcase/codellama_rule_nlp_50k/")
    parser.add_argument("--reward_model_name", type=str, default="../checkpoints/reward_model_codegpt_line")
    parser.add_argument("--reward_tokenizer_name", type=str, default='../reward_model_codegpt_line')
    parser.add_argument("--log_with", type=str, default='wandb')
    parser.add_argument("--learning_rate", type=float, default=1.41e-5)
    parser.add_argument("--output_max_length", type=int, default=512)

    parser.add_argument("--mini_batch_size", type=int, default=1)
    parser.add_argument("--batch_size", type=int, default=32)
    parser.add_argument("--ppo_epochs", type=int, default=4)
    parser.add_argument("--gradient_accumulation_steps", type=int, default=4)
    parser.add_argument("--adafactor", type=bool, default=False)
    parser.add_argument("--early_stopping", type=bool, default=False)
    parser.add_argument("--target_kl", type=float, default=0.1)

    parser.add_argument("--reward_baseline", type=float, default=0.0)
    parser.add_argument("--batched_gen", type=bool, default=False)
    parser.add_argument("--save_freq", type=int, default=50)

    parser.add_argument("--output_dir", type=str, default="runs/")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--steps", type=int, default=300)
    parser.add_argument("--init_kl_coef", type=float, default=0.2)
    parser.add_argument("--adap_kl_ctrl", type=bool, default=True)

    args = parser.parse_args()
    reward_model_name = args.reward_model_name
    # dataset_name = "lvwerra/stack-exchange-paired"
    config = PPOConfig(
        steps=args.steps,
        model_name=args.base_model_name,
        learning_rate=args.learning_rate,
        log_with=args.log_with,
        batch_size=args.batch_size,
        mini_batch_size=args.mini_batch_size,
        gradient_accumulation_steps=args.gradient_accumulation_steps,
        optimize_cuda_cache=True,
        early_stopping=args.early_stopping,
        target_kl=args.target_kl,
        ppo_epochs=args.ppo_epochs,
        seed=args.seed,
        init_kl_coef=args.init_kl_coef,
        adap_kl_ctrl=args.adap_kl_ctrl,
    )

    data = {}
    data['train'] = 'filter_train_cot_gpt_rl.csv'
    data['eval'] = 'filter_valid_cot_gpt_rl.csv' 
    data['test'] = 'filter_test_cot_gpt_rl.csv'
    dataset = load_dataset('../dataset/rl', data_files=data)
    train_dataset = dataset['train']

    tokenizer = AutoTokenizer.from_pretrained(args.base_tokenizer_name)
    if getattr(tokenizer, "pad_token", None) is None:
        tokenizer.pad_token = tokenizer.eos_token
    # We retrieve the dataloader by calling the `build_dataset` function.
    dataset = build_dataset(tokenizer, train_dataset)
    # set seed before initializing value head for deterministic eval
    set_seed(config.seed)
    # Now let's build the model, the reference model, and the tokenizer.
    current_device = Accelerator().local_process_index
    lora_config = LoraConfig(
        r=8,
        lora_alpha=16,
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM",
    )
    model = AutoModelForCausalLMWithValueHead.from_pretrained(
        config.model_name,
        load_in_8bit=True,
        device_map={"": current_device},
        peft_config=lora_config,
    )
    optimizer = None
    if args.adafactor:
        optimizer = Adafactor(
            filter(lambda p: p.requires_grad, model.parameters()),
            scale_parameter=False,
            relative_step=False,
            warmup_init=False,
            lr=config.learning_rate,
        )
    # We then build the PPOTrainer, passing the model, the reference model, the tokenizer
    ppo_trainer = PPOTrainer(
        config,
        model,
        ref_model=None,
        tokenizer=tokenizer,
        dataset=dataset,
        data_collator=collator,
        optimizer=optimizer,
    )
    # We then build the sentiment analysis pipeline using our reward model, passing the
    # model name and the sentiment analysis pipeline arguments. Let's also make sure to
    # set the device to the same device as the PPOTrainer.
    device = ppo_trainer.accelerator.device
    if ppo_trainer.accelerator.num_processes == 1:
        device = 0 if torch.cuda.is_available() else "cpu"  # to avoid a ` pipeline` bug

    reward_model = GPT2ForSequenceClassification.from_pretrained(reward_model_name).to(device)
    reward_tokenizer = GPT2Tokenizer.from_pretrained(reward_model_name)
    reward_tokenizer.add_special_tokens({"pad_token": "<PAD>"})
    reward_model.resize_token_embeddings(reward_model.config.vocab_size + 1) 

    # We then define the arguments to pass to the `generate` function. These arguments
    # are passed to the `generate` function of the PPOTrainer, which is a wrapper around
    # the `generate` function of the trained model.
    generation_kwargs = {
        # "min_length": -1,
        "top_k": 0.0,
        "top_p": 1.0,
        "do_sample": True,
        "pad_token_id": tokenizer.pad_token_id,
        "eos_token_id": 100_000,
    }
    output_min_length = 32
    output_max_length = args.output_max_length
    output_length_sampler = LengthSampler(output_min_length, output_max_length)
    
    for epoch, batch in tqdm(enumerate(ppo_trainer.dataloader)):
        if epoch >= config.total_ppo_epochs:
            break
        question_tensors = batch["input_ids"]

        response_tensors = ppo_trainer.generate(
            question_tensors,
            return_prompt=False,
            length_sampler=output_length_sampler,
            **generation_kwargs,
        )
        batch["response"] = tokenizer.batch_decode(response_tensors, skip_special_tokens=True)

        # Compute reward score (using the sentiment analysis pipeline)
        rewards = []
        texts = ['Focal method: '+q +'\nTest case:'+ r for q, r in zip(batch["query"], batch["response"])]
        for text in texts:
            input_token = reward_tokenizer(text, padding='max_length', truncation=True, max_length=1024, return_tensors="pt")
            inputs = {k: v.to("cuda") for k, v in input_token.items()}
            with torch.no_grad():
                predict_score = reward_model(**inputs).logits.cpu().numpy()[0][0]
            tmp_reward = torch.tensor(predict_score)-args.reward_baseline
            rewards.append(tmp_reward)
        # pipe_outputs = sentiment_pipe(texts, **sent_kwargs)
        # rewards = [torch.tensor(output[0]["score"] - args.reward_baseline) for output in pipe_outputs]

        # Run PPO step
        stats = ppo_trainer.step(question_tensors, response_tensors, rewards)
        ppo_trainer.log_stats(stats, batch, rewards)
        print('epoch:', epoch, flush=True)
        if args.save_freq and epoch and epoch % args.save_freq == 0:
             ppo_trainer.save_pretrained(os.path.join(args.output_dir, f"ppo_step_{epoch}"))
    ppo_trainer.save_pretrained(os.path.join(args.output_dir, "ppo_final_checkpoint/"))


