import os
from transformers import pipeline
import pandas as pd
import numpy as np
import json
import argparse
import torch
from sklearn.metrics import mean_squared_error
from sklearn.metrics import mean_absolute_error
from sklearn.metrics import r2_score
from transformers import (
    GPT2Config,
    T5Config,
    RobertaConfig,
    AutoConfig,
    AutoModelForSequenceClassification,
    T5ForSequenceClassification,
    T5ForConditionalGeneration,
    BertForSequenceClassification,
    GPT2ForSequenceClassification,
    GPT2LMHeadModel,
    RobertaModel,
    RobertaTokenizer,
    T5Tokenizer,
    AutoTokenizer,
    GPT2Tokenizer,
    DataCollatorWithPadding,
    EvalPrediction,
    HfArgumentParser,
    Trainer,
    TrainingArguments,
    default_data_collator,
    set_seed,
)

MODEL_CLASSES = {'codet5': (T5Config, T5ForSequenceClassification, RobertaTokenizer),
                 'codebert': (RobertaConfig, BertForSequenceClassification, RobertaTokenizer),
                 #'codebert': (AutoConfig, AutoModelForSequenceClassification, AutoTokenizer),
                 'codegpt': (GPT2Config, GPT2ForSequenceClassification, GPT2Tokenizer)}


def adj_r_squared(true_score_list, predict_score_list):
    SS_R = sum((true_score_list-predict_score_list)**2)
    SS_T = sum((true_score_list-np.mean(predict_score_list))**2)
    r_squared = 1-(float(SS_R))/SS_T
    adj_r = 1-(1-r_squared)*(len(true_score_list)-1)/(len(true_score_list)-len(predict_score_list)-1)
    return adj_r

def main(input_file, model_name, output_file, model_type):
    config_class, model_class, tokenizer_class = MODEL_CLASSES[model_type]
    with open(input_file) as f:
        data = json.load(f)

    model = model_class.from_pretrained(model_name)
    model.to("cuda")
    tokenizer = tokenizer_class.from_pretrained(model_name)
    tokenizer.add_special_tokens(
        {
            "pad_token": "<PAD>",
        }
    )
    model.resize_token_embeddings(model.config.vocab_size + 1)
    mse, mae, rs, ars = 0, 0, 0, 0

    #classifier = pipeline("sentiment-analysis", model=model_name)
    output_data = []
    true_score_list = []
    predict_score_list = []
    for item in data:
        project_id = item['project_id']
        bug_id = item['bug_id']
        fm = item['focal_method']
        target = item['test_case']
        true_score = item['line_cover_rate']
        src_fm = 'Focal method: ' + fm + '\n\n Test case: ' + target
        #predict_score = classifier(src_fm)[0]['score']
        #print(predict_score)
        batch = tokenizer(src_fm, padding='max_length', truncation=True, max_length=514, return_tensors="pt")
        inputs = {k: v.to("cuda") for k, v in batch.items()}
        with torch.no_grad():
            predict_score = model(**inputs).logits.cpu().numpy()
            predict_score = predict_score[0][0]

        #predict_score = classifier(src_fm)[0]['score']
        true_score_list.append(true_score)
        predict_score_list.append(predict_score)
        output_data.append([project_id, bug_id, fm, target, true_score, predict_score])

    #if not os.path.exists(output_file):
    #    os.makedirs(output_file)
    output_df = pd.DataFrame(output_data, columns=['project_id', 'bug_id', 'src_fm', 'target', 'true_score', 'predict_score'])
    output_df.to_csv(output_file, index=False)

    mse = mean_squared_error(true_score_list, predict_score_list)
    mae = mean_absolute_error(true_score_list, predict_score_list)
    rs = r2_score(true_score_list, predict_score_list)
    #ars = adj_r_squared(true_score_list, predict_score_list)

    return mse, mae, rs, ars

# python predict_reward.py --input_file="./test_athena.json" --model_name="/home/junweizhang/starcoder-main/result/reward_model_codebert" --output=""
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input_file", type=str, help='csv file containing the focal method and test case in defects4j projects.')
    parser.add_argument("--output", type=str, help="the output path.")
    parser.add_argument("--model_name", type=str, help='model and tokenizer path fine-tuning by the cot.')
    parser.add_argument("--model_type", type=str, help='type of model and tokenizer fine-tuning by the cot.')

    args = parser.parse_args()
    mse, mae, rs, ars = main(args.input_file, args.model_name, args.output, args.model_type)
    scores={}
    scores['MAE'] = mae
    scores['MSE'] = mse
    scores['RMSE'] = rs
    scores['ARMSE'] = ars
    print(scores)


