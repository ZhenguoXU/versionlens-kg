def select_evidence(records,api,target_version):
    matches=[]
    for record in records:
        if record['api']==api and target_version in record["applies_to"]:
            matches.append(record)
    return matches
