def average_scores(data):
    credit = [1, 0.9, 0.75, 0.5]
    averages = []
    for student in data:
        total = 0
        for grade, lateness in student:
            if lateness < 4:
                total += grade * credit[lateness]
        averages.append(total / len(student))
    return averages
