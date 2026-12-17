import pandas as pd

df = pd.read_csv('../result_evosuite.csv')
print(df.count())
#df['final_target'] = df['target_src_gen']
target_data = df['target'].tolist()
final_target_data = df['final_target'].tolist()
# Define paths for saving the data
target_path = "target.txt"
final_target_path = "final_target.txt"
# Save the data to txt files
with open(target_path, 'w', encoding='utf-8') as f:
    for item in target_data:
        item = str(item).replace("\n", "")
        f.write("%s\n" % item)

with open(final_target_path, 'w', encoding='utf-8') as f:
    for item in final_target_data:
        item = str(item).replace("\n", "")
        f.write("%s\n" % item)

