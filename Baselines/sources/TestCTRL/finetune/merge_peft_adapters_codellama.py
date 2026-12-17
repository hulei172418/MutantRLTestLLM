from transformers import AutoModelForCausalLM, AutoTokenizer, pipeline
from peft import PeftModel
import torch

import os
import argparse

def get_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base_model_name_or_path", type=str, default="../pretrain/codellama/7B/")
    parser.add_argument("--peft_model_path", type=str, default="../checkpoints/checkpoint_codellama_filter_cot_7b_combine_50k")
    parser.add_argument("--push_to_hub", action="store_true", default=False)

    return parser.parse_args()

def main():
    args = get_args()

    base_model = AutoModelForCausalLM.from_pretrained("../pretrain/codellama/7B/",
        return_dict=True,
        torch_dtype=torch.float16 
    )

    model = PeftModel.from_pretrained(base_model, args.peft_model_path)
    model = model.merge_and_unload()

    tokenizer = AutoTokenizer.from_pretrained("../pretrain/codellama/7B/")
    print("finish loading the model and tokenizer...")
    #inputs = tokenizer.encode("def print_hello_world():", return_tensors="pt")
    #print("input:", inputs)
    #outputs = model.generate(inputs)
    #print("outputs:", outputs)
    #print(tokenizer.decode(outputs[0]))
    
    #pipe = pipeline("text-generation", model=model, tokenizer=tokenizer)
    #print( pipe("def hello():") )

    #if args.push_to_hub:
    #    print(f"Saving to hub ...")
    #    model.push_to_hub("Jun112233/starcoder_testcase",use_auth_token=True)
    #    tokenizer.push_to_hub("Jun112233/starcoder_testcase",use_auth_token=True)
    #    #model.push_to_hub(f"{args.base_model_name_or_path}-merged", use_temp_dir=False, private=True)
    #    #tokenizer.push_to_hub(f"{args.base_model_name_or_path}-merged", use_temp_dir=False, private=True)
    #else:
    #    print(f"Saving to local file...", args.base_model_name_or_path)
    #    model.save_pretrained(f"{args.base_model_name_or_path}-merged")
    #    tokenizer.save_pretrained(f"{args.base_model_name_or_path}-merged")
    #    print(f"Model saved to {args.base_model_name_or_path}-merged")
    
    print("Saving to local file...")
    model.save_pretrained(f"{args.peft_model_path}-merged")
    tokenizer.save_pretrained(f"{args.peft_model_path}-merged")
    print(f"Model saved to {args.peft_model_path}-merged")

if __name__ == "__main__" :
    main()
