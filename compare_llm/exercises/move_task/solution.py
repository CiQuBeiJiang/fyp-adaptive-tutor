def move_task(to_do_list, from_index, to_index):
    task = to_do_list.pop(from_index)
    to_do_list.insert(to_index, task)
    return "Task '" + task + "' successfully moved to index " + str(to_index)
