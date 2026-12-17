import pandas as pd
from sklearn.metrics import cohen_kappa_score

df = pd.read_csv("./cot_quality.csv")

ratings1 = df['intention_rele1']   
ratings2 = df['intention_rele2']
kappa = cohen_kappa_score(ratings1, ratings2)
average_value1 = df['intention_rele1'].mean()
average_value2 = df['intention_rele2'].mean()
print(kappa, average_value1, average_value2)

ratings1 = df['intention_diversity1'] 
ratings2 = df['intention_diversity2']
kappa = cohen_kappa_score(ratings1, ratings2)
average_value1 = df['intention_diversity1'].mean()
average_value2 = df['intention_diversity2'].mean()
print(kappa, average_value1, average_value2)

ratings1 = df['input_rele1']  
ratings2 = df['input_rele2']
kappa = cohen_kappa_score(ratings1, ratings2)
average_value1 = df['input_rele1'].mean()
average_value2 = df['input_rele2'].mean()
print(kappa, average_value1, average_value2)

ratings1 = df['input_diversity1']  
ratings2 = df['input_diversity2']
kappa = cohen_kappa_score(ratings1, ratings2)
average_value1 = df['input_diversity1'].mean()
average_value2 = df['input_diversity2'].mean()
print(kappa, average_value1, average_value2)
