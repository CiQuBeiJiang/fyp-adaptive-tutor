def delete_task(to_do_list, task):
    to_do_list.remove(task)
    return "Task successfully deleted. " + str(len(to_do_list)) + " tasks remaining."
